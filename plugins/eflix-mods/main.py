# E-Flix Mods (Decky backend): asks ~/.local/share/eflix/switchmods.py, run as the Deck user.
import asyncio, json, os, pwd
import decky  # type: ignore

HOME = decky.DECKY_USER_HOME
SM = os.path.join(HOME, '.local/share/eflix/switchmods.py')


async def _run(*args):
    env = dict(os.environ, HOME=HOME)
    pre = None
    if os.geteuid() == 0:                      # never touch the user's files as root
        pw = pwd.getpwnam(decky.DECKY_USER)
        def pre():
            os.setgid(pw.pw_gid); os.setuid(pw.pw_uid)
    p = await asyncio.create_subprocess_exec('/usr/bin/python3', '-I', SM, *args, env=env, preexec_fn=pre,
                                             stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    out, err = await asyncio.wait_for(p.communicate(), 30)
    try:
        return json.loads(out.decode() or '{}')
    except Exception:
        decky.logger.error('switchmods: %s', err.decode()[-500:])
        return {}


class Plugin:
    async def status(self, *_):
        if not os.path.exists(SM):
            return {'missing': True, 'games': []}
        return await _run('json')

    async def set_mod(self, tid, name, on):
        return await _run('set', str(tid), str(name), 'on' if on else 'off')

    async def _main(self):
        pass

    async def _unload(self):
        pass
