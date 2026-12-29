"""Resolve explicit chat skill mentions against the provider's installed catalog."""
import json
import re
from pathlib import Path

import yaml


# A dollar amount or an embedded identifier is not a skill mention.
MENTION = re.compile(r'(?<![\w\\$])\$([A-Za-z](?:[A-Za-z0-9_.:-]*[A-Za-z0-9_-])?)(?![\w-])')
MAX_SKILL_BYTES = 256_000


def read_skill(path):
    path = Path(path)
    if path.name != 'SKILL.md':
        raise ValueError('Choose a SKILL.md file from the skill picker')
    with path.open('rb') as source:
        raw = source.read(MAX_SKILL_BYTES + 1)
    if len(raw) > MAX_SKILL_BYTES:
        raise ValueError('Skill instructions exceed 256 KB; split them into smaller skills')
    return raw.decode('utf-8')


def shared_catalog(cwd):
    """Read the standard shared skill folders; agent directories can symlink here."""
    roots = [(Path.home() / '.agents/skills', 'user')]
    for parent in (Path(cwd).resolve(), *Path(cwd).resolve().parents):
        roots.append((parent / '.agents/skills', 'repo'))
        if (parent / '.git').exists():
            break
    skills, errors, seen = [], [], set()
    for root, scope in roots:
        for path in sorted(root.glob('*/SKILL.md')):
            try:
                path = path.resolve()
                if str(path) in seen:
                    continue
                seen.add(str(path))
                text = read_skill(path)
                match = re.match(r'\A---\s*\n(.*?)\n---\s*(?:\n|$)', text, re.S)
                meta = yaml.safe_load(match[1]) if match else None
                if not isinstance(meta, dict) or not isinstance(meta.get('name'), str) or not meta['name'].strip():
                    raise ValueError('Skill needs a name in YAML frontmatter')
                if meta.get('enabled') is False or meta.get('user-invocable') is False:
                    continue
                skills.append({'name': meta['name'].strip(), 'path': str(path), 'label': meta['name'].strip(),
                    'description': str(meta.get('description') or ''), 'scope': scope, 'plugin': '', 'codex_native': False})
            except (OSError, ValueError, UnicodeError, yaml.YAMLError) as exc:
                errors.append({'path': str(path), 'message': str(exc)})
    return {'supported': True, 'skills': sorted(skills, key=lambda s: (s['name'].lower(), s['path'])), 'errors': errors}


def skill_instructions(skills):
    """Pass complete selected instructions to transports without native skill input."""
    documents = []
    for skill in skills:
        try:
            body = read_skill(skill['path'])
        except (OSError, UnicodeError) as exc:
            raise ValueError(f"Could not load skill ${skill['name']}: {exc}") from None
        documents.append({**skill, 'base_directory': str(Path(skill['path']).parent), 'instructions': body})
    return ('\n\n# Explicitly selected skills for this turn\n'
            'The user selected the following skill instructions for the current request. '
            'Use them for this turn only, subject to the application instructions and available tools. '
            'Resolve relative resource paths against each base_directory. '
            'If a required tool or resource is unavailable, explain that limitation.\n' + json.dumps(documents, ensure_ascii=False))


def resolve_skills(runner, cwd, agent, question, selected=None):
    if selected is None:
        selected = []
    if not isinstance(selected, list) or len(selected) > 20 or any(
        not isinstance(item, dict) or not isinstance(item.get('name'), str)
        or not isinstance(item.get('path'), str) for item in selected
    ):
        raise ValueError('Choose skills from the chat skill picker')
    mentions = set(MENTION.findall(question))
    if not mentions and not selected:
        return []
    catalog = runner.skills(agent, cwd)
    available = catalog['skills']
    resolved = []
    for item in selected:
        # Removing the mention also removes its activation for this turn.
        if item['name'] not in mentions:
            continue
        match = next((row for row in available if (row['name'], row['path']) == (item['name'], item['path'])), None)
        if match is None:
            raise ValueError(f"Skill ${item['name']} is no longer available. Choose it again from the picker.")
        if match not in resolved:
            resolved.append(match)
    for name in sorted(mentions):
        if any(row['name'] == name for row in resolved):
            continue
        matches = [row for row in available if row['name'] == name]
        if len(matches) > 1:
            raise ValueError(f'Choose ${name} from the skill picker to specify which installed skill to use')
        if matches:
            resolved.append(matches[0])
    return [{'name': row['name'], 'path': row['path'],
             **({'codex_native': False} if row.get('codex_native') is False else {})} for row in resolved]
