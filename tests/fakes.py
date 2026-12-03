"""In-memory GitLab with the same read methods as tka.gitlab.GitLab."""

from tka.gitlab import GitLabError, NotFound


class FakeGitLab:
    def __init__(self, issues=(), notes=None, mrs=None, user_mrs=None, activity=()):
        self._issues = {i['iid']: i for i in issues}
        self._notes = notes or {}
        self._mrs = mrs or {}
        self._user_mrs = user_mrs or {}
        self._activity = list(activity)
        self.calls = []
        self.fail = {}  # method -> raise on the Nth call (1-based)

    def _hit(self, name, *args):
        self.calls.append((name, args))
        n = sum(1 for c in self.calls if c[0] == name)
        if self.fail.get(name) == n:
            raise GitLabError(f'{name} failed')

    def set_issue(self, i):
        self._issues[i['iid']] = i

    def remove_issue(self, iid):
        self._issues.pop(iid, None)

    def me(self):
        return 'me'

    def issues(self, **params):
        self._hit('issues', params)
        out = []
        for i in self._issues.values():
            if i.get('state', 'opened') != 'opened':
                continue
            names = [a['username'] for a in i.get('assignees') or []]
            if 'assignee_username' in params and params['assignee_username'] not in names:
                continue
            if params.get('assignee_id') == 'None' and names:
                continue
            if params.get('assignee_id') == 'Any' and not names:
                continue
            if params.get('updated_after') and i['updated_at'] <= params['updated_after']:
                continue
            out.append(i)
        return out

    def issue(self, iid):
        self._hit('issue', iid)
        if iid not in self._issues:
            raise NotFound(f'{iid}')
        return self._issues[iid]

    def notes(self, iid):
        self._hit('notes', iid)
        return self._notes.get(iid, [])

    def related_mrs(self, iid):
        self._hit('related_mrs', iid)
        return self._mrs.get(iid, [])

    def user_mrs(self, username, state, updated_after=None):
        self._hit('user_mrs', username, state)
        return self._user_mrs.get(state, [])

    def mr_branch_activity(self, since_iso):
        self._hit('mr_branch_activity', since_iso)
        return self._activity
