"""Who is calling: shared by the chat, sign-in and sign-up limits."""

from fastapi import Request


def client_address(request: Request) -> str:
    # Through the ngrok tunnel every visitor arrives from 127.0.0.1; the
    # tunnel adds the visitor's own address at the end of X-Forwarded-For.
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"
