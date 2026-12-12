"""Create the TELEGRAM_SESSION_STRING used by the Telegram channel collector (run it yourself, once).

    .venv\\Scripts\\python.exe tools\\telegram_session.py

It asks for the api_id and api_hash from https://my.telegram.org, the phone number of the Telegram account
that will read public channels (preferably a dedicated account), the login code Telegram sends, and the
two-step verification password if one is set. Nothing is written to disk or sent anywhere except Telegram.

The printed session string grants full access to that Telegram account: treat it like a password. Paste it
only into the EXILENS secret store (Northflank secret group `exilens-secrets` as TELEGRAM_SESSION_STRING) and
never into chats, tickets or source code. To revoke it, end the session in Telegram:
Settings -> Devices -> Terminate the "EXILENS" session.
"""
import asyncio
import getpass
import sys


async def main() -> int:
    try:
        from telethon import TelegramClient
        from telethon.errors import SessionPasswordNeededError
        from telethon.sessions import StringSession
    except ImportError:
        print("Install the backend requirements first (telethon).")
        return 1

    api_id = input("api_id (digits): ").strip()
    if not api_id.isdigit():
        print("api_id must be digits.")
        return 1
    api_hash = getpass.getpass("api_hash (hidden): ").strip()
    phone = input("Phone number of the monitoring account (+994...): ").strip()

    client = TelegramClient(StringSession(), int(api_id), api_hash, device_model="EXILENS",
                            app_version="exilens-collector")
    await client.connect()
    try:
        await client.send_code_request(phone)
        code = input("Login code sent by Telegram: ").strip()
        try:
            await client.sign_in(phone=phone, code=code)
        except SessionPasswordNeededError:
            await client.sign_in(password=getpass.getpass("Two-step verification password (hidden): "))
        me = await client.get_me()
        session = client.session.save()
    finally:
        await client.disconnect()

    print()
    print(f"Signed in as: {me.first_name or ''} (@{me.username or 'no username'})")
    print("TELEGRAM_SESSION_STRING (secret - copy it into the Northflank secret group, then clear this window):")
    print()
    print(session)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
