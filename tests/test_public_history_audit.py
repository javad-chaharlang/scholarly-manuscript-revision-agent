from scripts.audit_public_history import SYNTHETIC_FIXTURES, content_issue, path_issue


def test_private_path_policy():
    assert path_issue('private_data/notes.txt', 'x')
    assert path_issue('example/author.pdf', 'x')
    assert path_issue('.env.local', 'x')
    assert path_issue('src/scholarly_revision/ui/pages/projects.py', 'x') is None
    assert path_issue('.env.example', 'x') is None
    for path, oid in SYNTHETIC_FIXTURES.items():
        assert path_issue(path, oid) is None
        assert path_issue(path, 'changed')


def test_secret_and_binary_signatures_without_exposing_values():
    assert content_issue(b'gh' + b'p_' + b'A' * 36) == 'credential-like signature'
    assert content_issue(b'example\x00data') == 'unreviewed binary'
    assert content_issue('متن مصنوعی'.encode('utf-8')) is None


def test_utf16_bom_text_is_scanned_not_exempted():
    assert content_issue('package==1.0\n'.encode('utf-16')) is None
    assert content_issue(('gh' + 'p_' + 'A' * 36).encode('utf-16')) == 'credential-like signature'
    assert content_issue('text\x00more'.encode('utf-16')) == 'unreviewed binary or control characters'
