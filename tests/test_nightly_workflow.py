"""Static regression tests for the nightly pre-release workflow.

The nightly release must reuse the installer build, publish only
pre-releases (never "latest"), and clean up only its own nightly tags.
These checks pin that shape without needing GitHub Actions to run.
"""

import os
import re

WORKFLOW = os.path.abspath(
    os.path.join(os.path.dirname(__file__), '..', '.github',
                 'workflows', 'nightly.yml'))
BUILD_WORKFLOW = os.path.abspath(
    os.path.join(os.path.dirname(__file__), '..', '.github',
                 'workflows', 'build-installers.yml'))

with open(WORKFLOW, encoding='utf-8') as handle:
    WORKFLOW_TEXT = handle.read()


def _job_section(text, job_id):
    """Return the raw YAML text of one top-level job."""
    starts = [m.start() for m in re.finditer(r'(?m)^  [\w-]+:', text)]
    for i, start in enumerate(starts):
        if text[start:].split(':', 1)[0].strip() == job_id:
            end = starts[i + 1] if i + 1 < len(starts) else len(text)
            return text[start:end]
    raise AssertionError(f'job {job_id} missing from workflow')


def test_triggers_on_nightly_push_and_manual_dispatch():
    assert re.search(r'(?m)^  push:\s*$', WORKFLOW_TEXT)
    assert re.search(r'(?m)^    branches: \[nightly\]\s*$', WORKFLOW_TEXT)
    assert re.search(r'(?m)^  workflow_dispatch:\s*$', WORKFLOW_TEXT)


def test_concurrency_cancels_superseded_runs():
    assert re.search(r'(?m)^concurrency:\s*$', WORKFLOW_TEXT)
    assert 'cancel-in-progress: true' in WORKFLOW_TEXT


def test_build_reuses_the_installer_workflow():
    build = _job_section(WORKFLOW_TEXT, 'build')
    assert 'uses: ./.github/workflows/build-installers.yml' in build


def test_release_needs_build_and_can_write_contents():
    release = _job_section(WORKFLOW_TEXT, 'release')
    assert re.search(r'(?m)^    needs: build\s*$', release)
    assert re.search(r'(?m)^      contents: write\s*$', release)


def test_release_only_runs_for_the_nightly_branch():
    # workflow_dispatch defaults to the default branch (`stable`).
    release = _job_section(WORKFLOW_TEXT, 'release')
    assert "if: github.ref == 'refs/heads/nightly'" in release


def test_release_downloads_all_installer_artifacts_merged():
    release = _job_section(WORKFLOW_TEXT, 'release')
    assert 'uses: actions/download-artifact@' in release
    assert re.search(r'(?m)^          merge-multiple: true\s*$', release)
    assert re.search(r'(?m)^          path: dist\s*$', release)


def test_release_is_a_prerelease_with_changelog_notes():
    release = _job_section(WORKFLOW_TEXT, 'release')
    assert re.search(r'gh release create "\$TAG" dist/\*', release)
    # A pre-release can never be marked "latest".
    assert '--prerelease' in release
    assert '--target "$GITHUB_SHA"' in release
    # The body is the CHANGELOG [Unreleased] section, not commit history.
    assert '--notes-file notes.md' in release
    assert 'scripts/extract_changelog.py Unreleased' in release
    assert 'git log' not in release
    # The footer names the exact commit and the build date.
    assert '${GITHUB_SHA}' in release
    assert 'date -u' in release


def test_tag_is_nightly_date_sha_run_number_and_attempt():
    # Run number + attempt keep a re-run of the same commit unique.
    assert ('nightly-$(date -u +%Y%m%d)-'
            '$(git rev-parse --short=7 HEAD)-r${GITHUB_RUN_NUMBER}'
            '-a${GITHUB_RUN_ATTEMPT}'
            ) in WORKFLOW_TEXT
    # Never the `v*` stable namespace.
    assert not re.search(r'TAG="v', WORKFLOW_TEXT)


def test_warns_when_dispatched_from_another_branch():
    warn = _job_section(WORKFLOW_TEXT, 'warn')
    assert "if: github.ref != 'refs/heads/nightly'" in warn
    assert '::warning::' in warn
    assert 'Run workflow' in warn


def test_cleanup_keeps_five_and_only_touches_nightly_prereleases():
    release = _job_section(WORKFLOW_TEXT, 'release')
    cleanup = release[release.index('Keep only the 5 newest'):]
    assert 'select(.isPrerelease)' in cleanup
    assert 'startswith("nightly-")' in cleanup
    # Newest by creation date, not by tag name: the run suffix does not
    # sort lexicographically.
    assert 'sort_by(.createdAt)' in cleanup
    assert 'sort_by(.tagName)' not in cleanup
    assert '.[5:]' in cleanup
    assert 'gh release delete "$tag" --yes --cleanup-tag' in cleanup


def test_no_non_default_secrets():
    used = set(re.findall(r'secrets\.([A-Za-z_][A-Za-z0-9_]*)',
                          WORKFLOW_TEXT))
    assert used <= {'GITHUB_TOKEN'}, \
        f'nightly must not use other secrets: {sorted(used)}'


def test_build_workflow_is_reusable_and_ignores_nightly_tags():
    with open(BUILD_WORKFLOW, encoding='utf-8') as handle:
        build_text = handle.read()
    assert re.search(r'(?m)^  workflow_call:\s*$', build_text)
    assert re.search(r"(?m)^    tags-ignore: \['nightly-\*'\]\s*$", build_text)
    # The stable release job also refuses nightly tags directly.
    assert "!startsWith(github.ref_name, 'nightly-')" in build_text


def test_build_workflow_does_not_double_build_nightly():
    with open(BUILD_WORKFLOW, encoding='utf-8') as handle:
        build_text = handle.read()
    # `nightly` pushes are built only through nightly.yml...
    assert re.search(r'(?m)^    branches-ignore: \[nightly\]\s*$', build_text)
    # ...while PRs targeting nightly still build: no branch filter on PRs.
    assert re.search(r'(?m)^  pull_request:\s*$', build_text)
