"""Read-only GitLab client over `glab api`, so auth is whatever `glab auth` has.

There is deliberately no way to send anything but GET.
"""

import json
import re
import subprocess
import urllib.parse
from pathlib import Path

API_TIMEOUT_S = 45


class GitLabError(RuntimeError):
    pass


class NotFound(GitLabError):
    pass


class GitLab:
    def __init__(self, host, project, runner=subprocess.run):
        self.host = host
        self.project = project
        self.pid = urllib.parse.quote(project, safe='')
        self._run = runner

    def api(self, path):
        cmd = ['glab', 'api', '--hostname', self.host, path]
        p = None
        # Run outside any checkout: glab reads repo-local config from the cwd.
        # Retry once; parallel calls occasionally trip over each other.
        for attempt in (1, 2):
            try:
                p = self._run(cmd, capture_output=True, text=True, timeout=API_TIMEOUT_S, cwd=str(Path.home()))
            except (subprocess.TimeoutExpired, PermissionError):
                if attempt == 2:
                    raise GitLabError(f'glab api {path}: no response in {API_TIMEOUT_S}s')
                continue
            if p.returncode == 0:
                break
            if re.search(r'\b404\b', p.stderr or p.stdout or ''):
                raise NotFound(f'glab api {path}: 404')
        if p is None or p.returncode != 0:
            msg = ((p.stderr or p.stdout) if p else '').strip()[:400]
            raise GitLabError(f'glab api {path}: {msg}')
        out = p.stdout.strip()
        try:
            return json.loads(out) if out else None
        except ValueError:
            raise GitLabError(f'glab api {path}: not JSON: {out[:200]}')

    def paged(self, path, per_page=100, max_pages=50):
        sep = '&' if '?' in path else '?'
        items = []
        for page in range(1, max_pages + 1):
            batch = self.api(f'{path}{sep}per_page={per_page}&page={page}') or []
            items.extend(batch)
            if len(batch) < per_page:
                break
        return items

    def me(self):
        return self.api('user')['username']

    def issues(self, **params):
        q = {'state': 'opened'}
        q.update({k: v for k, v in params.items() if v is not None})
        return self.paged(f'projects/{self.pid}/issues?{urllib.parse.urlencode(q)}')

    def issue(self, iid):
        return self.api(f'projects/{self.pid}/issues/{iid}')

    def notes(self, iid):
        return self.paged(f'projects/{self.pid}/issues/{iid}/notes?sort=asc&order_by=created_at')

    def related_mrs(self, iid):
        return self.api(f'projects/{self.pid}/issues/{iid}/related_merge_requests') or []

    def user_mrs(self, username, state, updated_after=None):
        params = {'author_username': username, 'state': state}
        if updated_after:
            params['updated_after'] = updated_after
        q = urllib.parse.urlencode(params)
        return self.paged(f'projects/{self.pid}/merge_requests?{q}')

    def mr_branch_activity(self, since_iso):
        q = urllib.parse.urlencode({'updated_after': since_iso, 'state': 'all'})
        return [{'target_branch': m['target_branch'], 'updated_at': m['updated_at']}
                for m in self.paged(f'projects/{self.pid}/merge_requests?{q}')]
