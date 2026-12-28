#!/usr/bin/env python3
"""Build standalone AMEA instructions and an archive of authored bundle files."""

import re
import zipfile
from pathlib import Path


def build(root=None):
    root = Path(root).resolve() if root else Path(__file__).resolve().parents[1]
    skills = [root / "skills" / name for name in ("amea", "amea-studio", "amea-create", "amea-recreate", "amea-edit")]
    documents = [folder / "SKILL.md" for folder in skills]
    documents += sorted((skills[0] / "references").glob("*.md"))
    sections = ["# AMEA — Animation Engineer Anything (Master Instructions)\n\n"
                "Default workflow (`workflow_id: studio-3d`): **AMEA Studio v3** in headless Blender 5.2+ Cycles GPU "
                "(SDF/lathe/bevel/braided geometry, anti-plastic PBR, warm-vs-cool studio/cinematic lighting and soft shadows, "
                "multi-shot dynamic 3D camera choreography with DOF and motion blur, monotone spline + spring acting, "
                "automated QA probes, visual proof-still gating, 16-bit optical finishing, and beat-synced 48 kHz stereo audio). "
                "Users do NOT need to prompt lighting, shadows, cameras, materials, or post-FX. "
                "Explicit `drawn-2d` (Blender Grease Pencil) and `anime-json` (`runner.py`) routes remain available when requested.\n"]
    for document in documents:
        text = document.read_text(encoding="utf-8")
        if document.name == "SKILL.md":
            text = text.split("---", 2)[2].strip()

        def local_link(match):
            label, target = match.groups()
            if "://" in target or target.startswith("#"):
                return match.group(0)
            resolved = (document.parent / target).resolve()
            if resolved not in documents:
                raise ValueError(f"Unbundled instruction link in {document}: {target}")
            return f"{label} (included section `{resolved.relative_to(root).as_posix()}`)"

        text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", local_link, text)
        sections.append(f"\n---\n\nIncluded section: `{document.relative_to(root).as_posix()}`\n\n{text.strip()}\n")
    prompt = root / "CHATGPT-AMEA.md"
    prompt.write_text("\n".join(sections), encoding="utf-8")
    files = [root / "README.md", root / "LICENSE", root / ".gitignore", root / "requirements.txt", prompt]
    for folder in (root / "skills", root / "tools", root / "tests"):
        files += [path for path in folder.rglob("*") if path.is_file()
                  and not any(part in {"__pycache__", ".work", ".runtime", "runtime", "vendor", "projects"} for part in path.relative_to(root).parts)
                  and path.suffix in {".md", ".py", ".json", ".yaml", ".txt"}]
    archive_path = root.parent / "AMEA.zip"
    temporary = archive_path.with_suffix('.zip.tmp')
    with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(set(files)):
            archive.write(path, "AMEA/" + path.relative_to(root).as_posix())
    temporary.replace(archive_path)
    return {"standalone_instructions": str(prompt), "archive": str(archive_path), "files": len(set(files)), "bytes": archive_path.stat().st_size}


if __name__ == "__main__":
    import json
    print(json.dumps(build(), indent=2))
