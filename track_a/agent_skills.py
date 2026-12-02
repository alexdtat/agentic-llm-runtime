"""Load explicitly enabled instruction files from the server's bundled catalog."""
from dataclasses import dataclass
import hashlib
from pathlib import Path
import re

CATALOG = Path(__file__).with_name('skills')


@dataclass(frozen=True)
class Skill:
    name: str
    text: str
    sha256: str


def load_skills(names):
    loaded = []
    seen = set()
    for name in names:
        if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', name) or name in seen:
            raise ValueError(f'Invalid or duplicate skill name: {name!r}')
        path = CATALOG / name / 'SKILL.md'
        if path.resolve() != path or not path.is_file():
            raise ValueError(f'Unknown bundled skill: {name}')
        raw = path.read_bytes()
        content = raw.decode('utf-8').strip()
        if not content:
            raise ValueError(f'Empty bundled skill: {name}')
        loaded.append(Skill(name, content, hashlib.sha256(raw).hexdigest()))
        seen.add(name)
    return tuple(loaded)


def manifest(skills):
    return [{'name': skill.name, 'sha256': skill.sha256} for skill in skills]
