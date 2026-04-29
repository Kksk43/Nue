import subprocess
import shlex
from typing import Union, List, Optional, Tuple

def run_command(
    command: Union[str, List[str]], 
    timeout: Optional[int] = None,
    capture_output: bool = True,
    check: bool = False,
    cwd: Optional[str] = None,
    env: Optional[dict] = None
) -> Tuple[bool, str, str]:
    """
    An enhanced method to run system commands
    
    Args:
        command: The command to execute (string or list)
        timeout: Timeout duration (in seconds)
        capture_output: Whether to capture output
        check: Whether to check the return code
        cwd: Working directory
        env: Environment variables
    
    Returns:
        tuple: (success status, standard output, error output)
    """
    try:
        # If it's a string, safely split the command using shlex.split
        if isinstance(command, str):
            cmd_list = shlex.split(command)
        else:
            cmd_list = command
        
        result = subprocess.run(
            cmd_list,
            timeout=timeout,
            capture_output=capture_output,
            text=True,
            check=check,
            cwd=cwd,
            env=env
        )
        
        return True, result.stdout, result.stderr
        
    except subprocess.TimeoutExpired:
        return False, "", "Command execution timed out"
    except subprocess.CalledProcessError as e:
        return False, e.stdout or "", e.stderr or f"Command execution failed with return code: {e.returncode}"
    except FileNotFoundError:
        return False, "", "Command not found"
    except Exception as e:
        return False, "", f"Execution error: {str(e)}"

def run_command_simple(command: str) -> str:
    """
    A simple command execution method that directly returns output
    
    Args:
        command: The command to execute
    
    Returns:
        str: Command output or error message
    """
    success, stdout, stderr = run_command(command, timeout=30)
    
    if success:
        return stdout.strip()
    else:
        return f"Error: {stderr}"
