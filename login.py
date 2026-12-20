#!/usr/bin/env python3
"""First login: create the Telethon session file of the calling account.

  .venv/bin/python login.py

Reads TG_API_ID, TG_API_HASH and TG_SESSION from the environment or .env, then asks
for the phone number, the login code Telegram sends you and, if the account has
two-step verification, its password (not echoed). The result is <TG_SESSION>.session:
it is a full login to the account, keep it private (chmod 600, never commit it).

Use a user account. Bots cannot make private calls.
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from call import load_env, need, session_path  # noqa: E402


async def main():
    from telethon import TelegramClient
    load_env()
    client = TelegramClient(session_path(), int(need('TG_API_ID')), need('TG_API_HASH'))
    await client.start()  # interactive: phone, code, 2FA password
    me = await client.get_me()
    await client.disconnect()
    try:
        os.chmod(session_path() + '.session', 0o600)
    except OSError:
        pass
    if me.bot:
        sys.exit('this is a bot account: bots cannot make private calls')
    print(f'logged in as {me.first_name or ""} (id {me.id}), session: {session_path()}.session')


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] in ('-h', '--help'):
        print(__doc__.strip())
        sys.exit(0)
    asyncio.run(main())
