import os
import nonebot
nonebot.init()
nonebot.load_from_toml("pyproject.toml", encoding="utf-8")

from nonebot_plugin_orm import migrate, StreamToLogger, _init_orm
from argparse import Namespace

from alembic.script import Script, ScriptDirectory
from typing_extensions import cast


def get_all_heads(config: migrate.AlembicConfig) -> list[str]:
    """
    Obtain the heads of the database
    """
    script = ScriptDirectory.from_config(config)
    heads = script.get_revisions(script.get_heads())
    return [rev.cmd_format(False, include_branches=True, tree_indicators=False) for rev in cast("tuple[Script]", heads)]


migration_file_dir = "./migrations/"

# Initialize ORM
_init_orm()

# Create AlembicConfig to check if the initial migration is completed. If not, perform the migration once.
cmd_opts = Namespace()
with migrate.AlembicConfig(
    stdout=StreamToLogger(), cmd_opts=cmd_opts
) as alembic_config:
    all_heads = get_all_heads(alembic_config)
    print("Current branches of all databases:", all_heads)
    if os.path.exists(migration_file_dir):
        print("Current all migration scripts:", os.listdir(migration_file_dir))

    if len(all_heads) > 0:
        print("The database has completed the initial migration.")
        exit()

    # Create a revision with the branch_label
    print("Migration script is being generated...")
    list(migrate.revision(
        config=alembic_config,
        message="init db",
        branch_label="nue",
        # version_path=migration_file_dir
    ))
    print("The migration script has been generated.")

    # Carry out the upgrade
    print("The database migration is currently in progress....")
    migrate.upgrade(alembic_config)
    print("Database migration has been completed.")

    all_heads = get_all_heads(alembic_config)
    print("Current branches of all databases:", all_heads)
    if os.path.exists(migration_file_dir):
        print("Current all migration scripts:", os.listdir(migration_file_dir))
