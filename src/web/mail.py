"""Email, or a folder of text files when no mail server is set."""
from __future__ import annotations

import smtplib
import ssl
import uuid
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path


def one_line(text: str) -> str:
    return " ".join(text.split())


class Mailer:
    def __init__(self, outbox: Path, host: str = "", port: int = 587, user: str = "",
                 password: str = "", sender: str = "requests@example.com"):
        self.outbox, self.host, self.port = outbox, host, port
        self.user, self.password, self.sender = user, password, sender

    def send(self, to: str, subject: str, body: str, reply_to: str, from_name: str) -> None:
        m = EmailMessage()
        m["To"], m["Reply-To"] = to, reply_to
        m["From"] = formataddr((one_line(from_name), self.sender))
        m["Subject"] = one_line(subject)[:150]
        m.set_content(body)
        if not self.host:
            self.outbox.mkdir(parents=True, exist_ok=True)
            (self.outbox / f"{uuid.uuid4().hex}.txt").write_text(
                f"To: {to}\nReply-To: {reply_to}\nSubject: {m['Subject']}\n\n{body}", encoding="utf-8")
            return
        context = ssl.create_default_context()
        if self.port == 465:
            server = smtplib.SMTP_SSL(self.host, self.port, timeout=20, context=context)
        else:
            server = smtplib.SMTP(self.host, self.port, timeout=20)
        with server as s:
            if self.port != 465:
                s.starttls(context=context)
            if self.user:
                s.login(self.user, self.password)
            s.send_message(m)
