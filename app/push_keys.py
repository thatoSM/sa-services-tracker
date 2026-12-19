"""Make a VAPID key pair for web push. Run:  python -m app.push_keys

It prints three lines. Paste them into your local .env (and into Render's Environment page when
you launch). The private key is a secret: never commit it, never paste it into a chat.
"""

from app.push import generate_keys


def main() -> None:
    public, private = generate_keys()
    print(f"VAPID_PUBLIC_KEY={public}")
    print(f"VAPID_PRIVATE_KEY={private}")
    print("VAPID_SUBJECT=mailto:you@example.com   <- change this to your own email address")


if __name__ == "__main__":
    main()
