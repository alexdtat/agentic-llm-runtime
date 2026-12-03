"""Generate credentials for one mounted server without replacing an existing .env."""
import os
from pathlib import Path
import re
import secrets
import sys


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python3 scripts/mounted-env.py /absolute/sshfs/mountpoint")
    mount = Path(sys.argv[1]).resolve(strict=True)
    if not mount.is_dir() or not re.fullmatch(r"[\w./ -]+", str(mount)) or mount == Path("/"):
        raise SystemExit("Choose a dedicated mount directory using letters, digits, spaces, dots, /, _ or -")
    values = {key: secrets.token_hex(24) for key in
              ("PROBE_TOKEN", "V2_EXECUTOR_TOKEN", "V2_MODEL_TOKEN", "EXPORT_GRANT")}
    os.umask(0o077)
    try:
        with Path(".env").open("x") as out:
            for key, value in values.items():
                print(f"{key}={value}", file=out)
            print(f"SSHFS_MOUNT='{mount}'", file=out)
    except FileExistsError:
        raise SystemExit(".env already exists. See .env.example to update it manually.")
    print("Created .env. Share only PROBE_TOKEN and EXPORT_GRANT with the client.")


if __name__ == "__main__":
    main()
