from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app import auth, config
from app.mail import send_sign_in_link
from app.models import User
from app.web import get_db, templates

router = APIRouter()


@router.get("/signin", response_class=HTMLResponse)
def signin_form(request: Request, user: User | None = Depends(auth.current_user)):
    return templates.TemplateResponse(request, "signin.html", {"user": user})


@router.post("/auth/request", response_class=HTMLResponse)
def request_link(
    request: Request,
    email: str = Form(...),
    db: Session = Depends(get_db),
    user: User | None = Depends(auth.current_user),
):
    """Email a sign-in link. The answer is the same whether or not the address was known."""
    try:
        token = auth.create_magic_link(db, email, auth.client_ip_hash(request))
    except auth.AuthError as error:
        return templates.TemplateResponse(
            request, "signin.html", {"user": user, "error": str(error)}, status_code=400
        )
    except auth.RateLimited as error:
        return templates.TemplateResponse(
            request,
            "signin.html",
            {"user": user, "error": "Too many sign-in requests. Try again later."},
            status_code=429,
            headers={"Retry-After": str(error.retry_after)},
        )

    link = f"{config.BASE_URL}/auth/verify?token={token}"
    send_sign_in_link(auth.normalize_email(email), link)
    return templates.TemplateResponse(request, "signin.html", {"user": user, "sent": True})


@router.get("/auth/verify")
def verify(request: Request, token: str, db: Session = Depends(get_db)):
    """Open the link from the email. A GET that signs you in, so it works from any mail app."""
    try:
        user = auth.use_magic_link(db, token)
    except auth.AuthError as error:
        return templates.TemplateResponse(
            request, "signin.html", {"user": None, "error": str(error)}, status_code=400
        )
    response = RedirectResponse("/", status_code=303)
    response.set_cookie(
        auth.COOKIE_NAME,
        auth.make_session_cookie(user),
        max_age=auth.SESSION_LIFETIME_SECONDS,
        httponly=True,
        samesite="lax",
        secure=config.BASE_URL.startswith("https://"),
    )
    return response


@router.post("/auth/signout")
def signout():
    response = RedirectResponse("/", status_code=303)
    response.delete_cookie(auth.COOKIE_NAME)
    return response
