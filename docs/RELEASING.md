# Releasing Etikettor

Releases go to PyPI automatically when a GitHub release is published
(`.github/workflows/release.yml`). The upload uses **PyPI Trusted Publishing**: GitHub Actions proves its identity
to PyPI via OpenID Connect, so no API token or password is stored anywhere in the repository or its secrets.

## One-time setup (by hand, maintainer only)

1. **PyPI account** with two-factor authentication: <https://pypi.org/account/register/>.
2. **Pending trusted publisher** on PyPI (the project does not exist yet, so it is created by the first upload):
   <https://pypi.org/manage/account/publishing/> → *Add a new pending publisher* → *GitHub*:

   | Field | Value |
   |---|---|
   | PyPI project name | `etikettor` |
   | Owner | `dajuly20` |
   | Repository name | `etikettor` |
   | Workflow name | `release.yml` |
   | Environment name | `pypi` |

   After the first successful upload the pending publisher turns into a normal trusted publisher of the project
   (*Manage project → Publishing*).
3. **GitHub environment** `pypi`: repository *Settings → Environments → New environment* → `pypi`. Recommended:
   *Required reviewers* = yourself (every upload then waits for a click) and *Deployment branches and tags* →
   only tags `v*`.

Optional dry run on TestPyPI: register a pending publisher on <https://test.pypi.org/manage/account/publishing/>
with the same values but environment `testpypi`, and add a job with
`repository-url: https://test.pypi.org/legacy/` to a copy of the workflow.

## Every release

1. Set the version in `etikettor/__init__.py` (`__version__ = "X.Y.Z"`); `pyproject.toml` reads it from there.
2. Rename `## Unreleased` in `CHANGELOG.md` to `## X.Y.Z – YYYY-MM-DD – …`.
3. Run the tests (see README, *Tests*) and check the package locally:

   ```bash
   python3 -m venv /tmp/build-venv && /tmp/build-venv/bin/pip install build twine
   /tmp/build-venv/bin/python -m build && /tmp/build-venv/bin/twine check --strict dist/*
   ```

4. Commit, tag `vX.Y.Z`, push the branch and the tag.
5. On GitHub: *Releases → Draft a new release* → tag `vX.Y.Z` → *Publish release*. The workflow checks that the tag
   matches `__version__`, builds sdist and wheel, and (after the environment approval, if configured) uploads them.
6. Check <https://pypi.org/project/etikettor/> and `pipx install etikettor` (or `pipx upgrade etikettor`).

A version number can be uploaded to PyPI only once. If a release fails after the upload, fix it with a new version.
