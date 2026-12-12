"""All document clients must resolve configured roots from the same owner.

The subprocess pattern matters: ``settings`` is a process singleton resolved
at import, so env-root agreement can only be proven in a fresh interpreter
with ``UDOS_*_ROOT`` set before import. The disposable-root cases below
extend the same pattern to file discovery and Doc Library classification.
"""
import os
import subprocess
import sys
from pathlib import Path


def test_custom_vault_roots_agree_across_binder_import_reader_and_editor(tmp_path):
    root = Path(__file__).resolve().parents[2]
    env = {**os.environ, 'PYTHONPATH': str(root / 'backend'),
           'UDOS_HOME': str(tmp_path / 'runtime'),
           'UDOS_VAULT_ROOT': str(tmp_path / 'Personal'),
           'UDOS_SHARED_ROOT': str(tmp_path / 'Community'),
           'UDOS_PUBLIC_ROOT': str(tmp_path / 'Reference')}
    code = '''
from app.core.settings import settings
from app.api.vault_api import VAULT_LAYERS
from app.api.user_workflow import _vault_layer_by_id
from app.services.library_index import get_default_vault_paths, WORKSPACE_ROOTS
from app.flow.binder_engine import VAULT_ROOT
from app.surfaces.documentation_api import _CONTENT_ROOTS
from pathlib import Path
roots = {"user": settings.vault_root, "shared": settings.shared_vault_root, "public": settings.public_vault_root}
for name, path in roots.items():
    assert get_default_vault_paths()[name] == path
    assert Path(_vault_layer_by_id(name)["path"]) == path
    assert _CONTENT_ROOTS[name if name != "user" else "vault"] == path
assert VAULT_ROOT == settings.vault_root
assert WORKSPACE_ROOTS == [settings.shared_vault_root, settings.public_vault_root]
'''
    subprocess.run([sys.executable, '-c', code], cwd=root, env=env, check=True, capture_output=True, text=True)
    assert not (tmp_path / 'Personal').exists()


def _env(tmp_path):
    return {**os.environ, 'PYTHONPATH': str(Path(__file__).resolve().parents[2] / 'backend'),
           'UDOS_HOME': str(tmp_path / 'runtime'),
           'UDOS_VAULT_ROOT': str(tmp_path / 'Personal'),
           'UDOS_SHARED_ROOT': str(tmp_path / 'Community'),
           'UDOS_PUBLIC_ROOT': str(tmp_path / 'Reference')}


def test_vault_file_discovery_scans_disposable_roots(tmp_path):
    """Settings-derived discovery scans tmp roots; explicit roots still win."""
    personal = tmp_path / 'Personal'
    shared = tmp_path / 'Community'
    public = tmp_path / 'Reference'
    personal.mkdir(parents=True)
    shared.mkdir(parents=True)
    (personal / 'note.md').write_text('# Note\n\nDisposable personal note.\n', encoding='utf-8')
    (shared / 'team.md').write_text('# Team\n\nDisposable shared note.\n', encoding='utf-8')
    # Paths reach the child only through argv (sys.argv), never by string
    # interpolation into the program text: a tmp path containing a quote or
    # backslash would otherwise corrupt the child program.
    program = '''
import sys
from pathlib import Path
from app.services import vault_file_discovery as discovery
from app.core.settings import settings

personal, shared, public = (Path(arg) for arg in sys.argv[1:4])
resolved = discovery.resolve_vault_paths()
expected = {"user": settings.vault_root, "shared": settings.shared_vault_root, "public": settings.public_vault_root}
assert resolved == expected, (resolved, expected)
entries = discovery.discover_files("all")
assert any(e.filename == "note.md" and e.source == "user" for e in entries), [(e.source, e.path) for e in entries]
assert any(e.filename == "team.md" and e.source == "shared" for e in entries), [(e.source, e.path) for e in entries]
explicit = discovery.discover_files("all", vault_paths={"user": personal, "shared": shared, "public": public})
assert {e.filename for e in explicit} == {"note.md", "team.md"}, [(e.source, e.path) for e in explicit]
'''
    result = subprocess.run(
        [sys.executable, '-c', program, str(personal), str(shared), str(public)],
        cwd=str(Path(__file__).resolve().parents[2]),
        env=_env(tmp_path), capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_binder_links_resolve_inside_disposable_personal_root(tmp_path):
    """Binder link resolution stays inside the configured personal root.

    ``binder_engine`` resolves ``VAULT_ROOT`` from settings at import, so the
    agreement is proven in a fresh interpreter with env roots set first —
    the same subprocess pattern as the agreement test above.
    """
    root = Path(__file__).resolve().parents[2]
    env = _env(tmp_path)
    binder_dir = tmp_path / 'Personal' / 'garden-project'
    binder_dir.mkdir(parents=True)
    (binder_dir / 'binder.json').write_text('{"id": "garden-project"}', encoding='utf-8')
    program = '''
import sys
from pathlib import Path
from app.core.settings import settings
from app.flow.binder_engine import VAULT_ROOT, get_binder_documents_dir

personal = Path(sys.argv[1])
resolved = Path(get_binder_documents_dir("garden-project")).resolve()
assert resolved.is_relative_to(VAULT_ROOT.resolve()), (resolved, VAULT_ROOT)
assert resolved.is_relative_to(personal.resolve()), (resolved, personal)
assert settings.vault_root == personal
'''
    result = subprocess.run(
        [sys.executable, '-c', program, str(tmp_path / 'Personal')],
        cwd=str(root), env=env, capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_wiki_badges_name_effective_roots_not_legacy_layout(tmp_path):
    """Wiki tree/search badges carry the settings-effective paths (§3.4).

    The handlers are driven with a minimal fake request under disposable
    roots; the legacy ``~/Vault`` / ``~/Shared`` / ``~/Public`` short labels
    must never appear. Source keys stay ``vault``/``shared``/``public`` —
    clients depend on them.
    """
    personal = tmp_path / 'DocumentVault' / 'Personal'
    shared = tmp_path / 'DocumentVault' / 'Shared'
    public = tmp_path / 'DocumentVault' / 'Public'
    personal.mkdir(parents=True)
    shared.mkdir(parents=True)
    (personal / 'note.md').write_text('# Note\\n', encoding='utf-8')
    program = '''
import asyncio, json, sys
from pathlib import Path
from app.core.settings import settings
from app.surfaces.documentation_api import handle_docs_wiki_tree

class FakeRequest:
    query = {}

async def main():
    response = await handle_docs_wiki_tree(FakeRequest())
    payload = json.loads(response.text)
    badges = {vault["source"]: vault["badge"] for vault in payload["vaults"]}
    expected = {
        "vault": str(settings.vault_root),
        "shared": str(settings.shared_vault_root),
        "public": str(settings.public_vault_root),
    }
    assert badges == expected, (badges, expected)
    text = response.text
    for legacy in ("~/Vault", "~/Shared", "~/Public"):
        assert legacy not in text, legacy
    # The disposable personal root is what the tree actually scanned.
    assert any(item.get("path") == "note.md" for vault in payload["vaults"] if vault["source"] == "vault" for item in vault["items"]), payload["vaults"]

asyncio.run(main())
'''
    env = {**os.environ, 'PYTHONPATH': str(Path(__file__).resolve().parents[2] / 'backend'),
           'UDOS_HOME': str(tmp_path / 'runtime'),
           'UDOS_VAULT_ROOT': str(personal),
           'UDOS_SHARED_ROOT': str(shared),
           'UDOS_PUBLIC_ROOT': str(public)}
    result = subprocess.run(
        [sys.executable, '-c', program],
        cwd=str(Path(__file__).resolve().parents[2]), env=env,
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_doc_library_classification_uses_disposable_roots(tmp_path):
    """A repo under a tmp vault root is vault_or_docs; a code repo stays project."""
    personal = tmp_path / 'Personal'
    personal_repo = personal / 'notes-repo'
    personal_repo.mkdir(parents=True)
    (personal_repo / 'readme.md').write_text('# Notes\n', encoding='utf-8')
    code_repo = tmp_path / 'outside' / 'code-project'
    code_repo.mkdir(parents=True)
    (code_repo / 'package.json').write_text('{}', encoding='utf-8')
    (code_repo / 'src').mkdir()
    program = '''
import sys
from pathlib import Path
from app.api.developer_api import _classify_repo, _vault_non_code_roots
from app.core.settings import settings

personal_repo, code_repo = Path(sys.argv[1]), Path(sys.argv[2])
roots = _vault_non_code_roots()
configured = settings.vault_paths()
assert tuple(configured.values()) == roots, (tuple(configured.values()), roots)
assert _classify_repo(personal_repo) == "vault_or_docs", _classify_repo(personal_repo)
assert _classify_repo(code_repo) == "project", _classify_repo(code_repo)
'''
    result = subprocess.run(
        [sys.executable, '-c', program, str(personal_repo), str(code_repo)],
        cwd=str(Path(__file__).resolve().parents[2]),
        env=_env(tmp_path), capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
