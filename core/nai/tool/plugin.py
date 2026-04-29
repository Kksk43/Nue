from __future__ import annotations

from nonebot import logger

from .base import BaseTool

import json
import sys
import inspect
import traceback
from dataclasses import dataclass, field
from importlib import import_module
from pathlib import Path
from types import ModuleType
from typing import Dict, Iterable, Iterator, List, Optional, Set, Type


# ----------------------------
# Errors
# ----------------------------

class PluginError(Exception):
    pass

class MissingDependencyError(PluginError):
    def __init__(self, plugin_id: str, missing: str):
        super().__init__(f"Plugin '{plugin_id}' is missing dependency '{missing}'")
        self.plugin_id = plugin_id
        self.missing = missing

class CycleError(PluginError):
    def __init__(self, cycle: List[str]):
        super().__init__("Dependency cycle detected: " + " -> ".join(cycle))
        self.cycle = cycle

class PluginLoadError(PluginError):
    def __init__(self, plugin_id: str, exc: BaseException):
        super().__init__(f"Failed to load plugin '{plugin_id}': {exc}")
        self.plugin_id = plugin_id
        self.exc = exc


# ----------------------------
# Data model
# ----------------------------

@dataclass(frozen=True)
class PluginManifest:
    plugin_id: str
    entry: str
    depends: List[str] = field(default_factory=list)
    optional_depends: List[str] = field(default_factory=list)
    path: Optional[Path] = None


# ----------------------------
# Utilities: relative dependency resolution
# ----------------------------

def _normalize_import_path(p: str) -> str:
    return p.replace("/", ".").strip(".")

def resolve_dependency_ref(current_entry: str, dep_ref: str) -> str:
    """
    Resolve a dependency reference.

    dep_ref can be:
      - absolute plugin/module id: "beta" or "my_pkg.beta"
      - relative module refs: "./helpers", "../shared", "../../x"

    Resolution is based on current_entry import path (e.g., "alpha" or "myapp.plugins.alpha").
    """
    dep_ref = dep_ref.strip()
    if not dep_ref:
        raise ValueError("Empty dependency reference")

    # Absolute (no ./ or ../ prefix)
    if not (dep_ref.startswith("./") or dep_ref.startswith("../")):
        return _normalize_import_path(dep_ref)

    # Relative
    entry_parts = current_entry.split(".")
    rel = dep_ref

    up = 0
    while rel.startswith("../"):
        up += 1
        rel = rel[3:]

    if rel.startswith("./"):
        rel = rel[2:]

    rel = _normalize_import_path(rel)

    # base = current package (for ./) OR parent packages (for ../)
    if up > 0:
        if up >= len(entry_parts):
            raise ValueError(f"Relative dependency '{dep_ref}' goes above root of '{current_entry}'")
        base_parts = entry_parts[:-up]
    else:
        base_parts = entry_parts[:]  # same package

    if rel:
        return ".".join(base_parts + rel.split("."))
    return ".".join(base_parts)


# ----------------------------
# Graph + topo sort (with cycle detection)
# ----------------------------

def topo_sort(nodes: Iterable[str], edges: Dict[str, Set[str]]) -> List[str]:
    """
    edges: node -> set(dependencies). Load dependencies first, then node.
    Returns a load order.

    Uses DFS with explicit cycle detection.
    """
    order: List[str] = []
    perm: Set[str] = set()
    temp: Set[str] = set()
    stack: List[str] = []

    def visit(n: str):
        if n in perm:
            return
        if n in temp:
            # extract cycle from stack
            if n in stack:
                i = stack.index(n)
                raise CycleError(stack[i:] + [n])
            raise CycleError([n, n])
        temp.add(n)
        stack.append(n)
        for d in edges.get(n, set()):
            if d in edges:  # only visit known plugin nodes here
                visit(d)
        stack.pop()
        temp.remove(n)
        perm.add(n)
        order.append(n)

    for n in nodes:
        if n not in perm:
            visit(n)

    return order


# ----------------------------
# Discovery
# ----------------------------

def read_manifest(manifest_path: Path) -> PluginManifest:
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    plugin_id = data["id"]
    entry = data.get("entry", plugin_id)
    depends = list(data.get("depends", []))
    optional_depends = list(data.get("optional_depends", []))
    return PluginManifest(
        plugin_id=plugin_id,
        entry=_normalize_import_path(entry),
        depends=depends,
        optional_depends=optional_depends,
        path=manifest_path.parent
    )

def discover_plugins(plugin_dirs: Iterable[Path]) -> Dict[str, PluginManifest]:
    """
    Scans each directory for */plugin.json
    """
    manifests: Dict[str, PluginManifest] = {}
    for d in plugin_dirs:
        d = d.resolve()
        if not d.exists():
            continue
        for manifest_path in d.glob("*/plugin.json"):
            m = read_manifest(manifest_path)
            if m.plugin_id in manifests:
                raise PluginError(f"Duplicate plugin id '{m.plugin_id}' at {manifest_path}")
            manifests[m.plugin_id] = m
    return manifests


# ----------------------------
# Loader
# ----------------------------

@dataclass
class LoadedPlugin:
    manifest: PluginManifest
    module: object

class PluginLoader:
    def __init__(self, plugin_dirs: Iterable[str | Path]):
        self.plugin_dirs = [Path(p) for p in plugin_dirs]
        self.manifests: Dict[str, PluginManifest] = {}
        self.loaded: Dict[str, LoadedPlugin] = {}

    def _ensure_sys_path(self):
        """
        Put plugin dirs on sys.path so import_module(entry) works.
        """
        for d in self.plugin_dirs:
            ds = str(d.resolve())
            if ds not in sys.path:
                sys.path.insert(0, ds)
    
    def _build_graph(self) -> tuple[Dict[str, Set[str]], Dict[str, List[str]]]:
        """
        Build dependency edges between plugins and resolved internal module deps.
        Returns: (plugin_edges, internal_module_deps)
        """
        plugin_edges: Dict[str, Set[str]] = {pid: set() for pid in self.manifests}
        internal_module_deps: Dict[str, List[str]] = {pid: [] for pid in self.manifests}

        for pid, m in self.manifests.items():
            # Required deps
            for dep in m.depends:
                if dep.startswith("./") or dep.startswith("../"):
                    internal_module_deps[pid].append(resolve_dependency_ref(m.entry, dep))
                else:
                    plugin_edges[pid].add(dep)

            # Optional deps (only if discovered)
            for dep in m.optional_depends:
                if dep.startswith("./") or dep.startswith("../"):
                    internal_module_deps[pid].append(resolve_dependency_ref(m.entry, dep))
                else:
                    if dep in self.manifests:
                        plugin_edges[pid].add(dep)

        # Validate required plugin deps exist
        for pid, deps in plugin_edges.items():
            for dep in deps:
                if dep not in self.manifests:
                    raise MissingDependencyError(pid, dep)

        return plugin_edges, internal_module_deps

    def _closure(self, roots: Iterable[str], edges: Dict[str, Set[str]]) -> Set[str]:
        """
        Return the set of nodes reachable from roots by following dependency edges.
        (i.e., include roots + all their deps recursively)
        """
        wanted: Set[str] = set()
        stack = list(roots)

        while stack:
            n = stack.pop()
            if n in wanted:
                continue
            wanted.add(n)
            for d in edges.get(n, set()):
                stack.append(d)

        return wanted

    def load_selected(self, plugin_ids: Iterable[str]) -> List[LoadedPlugin]:
        """
        Load only the specified plugin ids (plus their required deps and any discovered
        optional deps), in dependency order.
        """
        self._ensure_sys_path()
        if not self.manifests:
            self.manifests = discover_plugins(self.plugin_dirs)

        requested = list(plugin_ids)
        if not requested:
            return []

        # Validate requested ids exist
        missing = [pid for pid in requested if pid not in self.manifests]
        if missing:
            raise PluginError(f"Unknown plugin id(s): {', '.join(missing)}")

        plugin_edges, internal_module_deps = self._build_graph()

        # Compute the dependency closure from requested plugins
        wanted = self._closure(requested, plugin_edges)

        # Restrict nodes/edges to the subgraph we actually want to load
        sub_edges: Dict[str, Set[str]] = {
            pid: {d for d in plugin_edges.get(pid, set()) if d in wanted}
            for pid in wanted
        }

        # Topo sort only the wanted nodes
        order = topo_sort(wanted, sub_edges)

        # Load in order
        result: List[LoadedPlugin] = []
        for pid in order:
            lp = self._load_one(pid, internal_module_deps.get(pid, []))
            result.append(lp)

        return result

    def load_all(self) -> List[LoadedPlugin]:
        self._ensure_sys_path()
        self.manifests = discover_plugins(self.plugin_dirs)

        plugin_edges, internal_module_deps = self._build_graph()

        # Compute load order
        order = topo_sort(self.manifests.keys(), plugin_edges)

        # Load in order
        result: List[LoadedPlugin] = []
        for pid in order:
            lp = self._load_one(pid, internal_module_deps[pid])
            result.append(lp)

        return result

    def _load_one(self, plugin_id: str, internal_deps: List[str]) -> LoadedPlugin:
        if plugin_id in self.loaded:
            return self.loaded[plugin_id]

        m = self.manifests[plugin_id]

        try:
            # 1) import entry module
            mod = import_module(m.entry)

            # 2) import internal/relative dependencies (resolved to import paths)
            #    This ensures helper modules are initialized too.
            for imp in internal_deps:
                import_module(imp)

            # 3) optional lifecycle hook
            #    plugin can expose: def register(registry): ...
            #    or def init(): ...
            if hasattr(mod, "init") and callable(mod.init):
                mod.init()

            lp = LoadedPlugin(manifest=m, module=mod)
            self.loaded[plugin_id] = lp
            return lp

        except BaseException as exc:
            # Attach stack trace for debugging
            tb = traceback.format_exc()
            raise PluginLoadError(plugin_id, Exception(f"{exc}\n{tb}")) from exc

    def _iter_imported_plugin_modules(self, manifest: PluginManifest) -> Iterator[ModuleType]:
        """
        Yield *already-imported* modules that belong to this plugin.

        Primary filter: module.__file__ under manifest.path
        Fallback filter: module name matches entry prefix.
        """
        entry_prefix = manifest.entry + "."
        entry_name = manifest.entry
        root: Optional[Path] = manifest.path.resolve() if manifest.path else None

        for mod in list(sys.modules.values()):
            if not isinstance(mod, ModuleType):
                continue
            name = getattr(mod, "__name__", None)
            if not name:
                continue

            # Prefer filesystem-based ownership if we know the plugin root dir
            if root is not None:
                f = getattr(mod, "__file__", None)
                if not f:
                    # namespace packages may have no __file__; still allow prefix match below
                    pass
                else:
                    try:
                        p = Path(f).resolve()
                        if root in p.parents or p == root:
                            yield mod
                            continue
                    except Exception:
                        pass

            # Fallback: module name is entry or a submodule of entry
            if name == entry_name or name.startswith(entry_prefix):
                yield mod

    def get_tool_class(
        self,
        plugin_id: str,
        *,
        attr_value_candidates: Iterable[str] = None,
    ) -> List[BaseTool]:
        """
        Find and return the BaseTool subclass for the given plugin_id by scanning
        already-imported modules that belong to the plugin.

        - Excludes `BaseTool` itself.
        """
        if not self.manifests:
            # manifests may not be discovered if you only did load_selected/load_all earlier in another instance
            self.manifests = discover_plugins(self.plugin_dirs)

        if plugin_id not in self.manifests:
            raise PluginError(f"Unknown plugin id '{plugin_id}'")

        m = self.manifests[plugin_id]

        # Ensure plugin is loaded if not already (optional but often helpful)
        if plugin_id not in self.loaded:
            # If you truly guarantee everything is loaded already, you can remove this.
            self._ensure_sys_path()
            self._load_one(plugin_id, internal_deps=[])

        modules = list(self._iter_imported_plugin_modules(m))
        candidates: list[BaseTool] = []

        for mod in modules:
            for _, obj in inspect.getmembers(mod, inspect.isclass):
                # Only consider classes actually defined in this module (not re-exported imports)
                if getattr(obj, "__module__", None) != mod.__name__:
                    continue
                try:
                    if obj is BaseTool:
                        continue
                    if issubclass(obj, BaseTool):
                        candidates.append(obj)
                except TypeError:
                    # obj isn't a "normal" class for issubclass purposes
                    continue

        if not candidates:
            raise PluginError(
                f"No subclass of {BaseTool.__name__} found for plugin '{plugin_id}' "
                f"in imported modules under {m.path or '(unknown path)'}"
            )
        
        if attr_value_candidates is None:
            attr_value_candidates = [plugin_id]

        # Multiple candidates: try to pick the one that attribute (name) is in attr_value_candidates
        matched: list[BaseTool] = []
        for cls in candidates:
            if not hasattr(cls, 'name'):
                continue
            attr_value = getattr(cls, 'name')
            if attr_value not in attr_value_candidates:
                continue
            if attr_value in matched:
                logger.warning(
                    f"There are tool classes with the same name ({attr_value}) under the same plugin_id ({plugin_id}):\n"
                    f"{matched[attr_value].__module__}.{matched[attr_value].__name__} (loaded)\n"
                    f"{cls.__module__}.{cls.__name__} (skipped)"
                )
                continue
            matched.append(cls)

        if not matched:
            raise PluginError(
                f"Multiple {BaseTool.__name__} subclasses found for plugin '{plugin_id}', "
                f"but none had an id attribute matching in '{attr_value_candidates}'. Found:\n  - "
                + "\n  - ".join(f"{c.__module__}.{c.__name__}" for c in candidates)
            )

        return matched


if __name__ == "__main__":
    # loader = PluginLoader(["./plugins"])
    # loaded = loader.load_all()
    # print("Loaded order:", [p.manifest.plugin_id for p in loaded])
    pass
