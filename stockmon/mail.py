"""Gmail SMTP 발송. 받는 주소는 STOCK_MAIL_TO(쉼표로 구분)에서만 읽고 로그에 남기지 않는다."""

import os
import re
import smtplib
from email.message import EmailMessage
from email.utils import make_msgid


def recipients():
    return [x.strip() for x in re.split(r"[,;\s]+", os.environ.get("STOCK_MAIL_TO", "")) if x.strip()]


def send(subject, text, html, image=None):
    user, pw = os.environ["GMAIL_USER"], os.environ["GMAIL_APP_PASSWORD"]
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, user, ", ".join(recipients())
    msg.set_content(text)
    if image:
        cid = make_msgid(domain="stockmon.local")
        msg.add_alternative(html.replace("cid:chart", f"cid:{cid[1:-1]}"), subtype="html")
        msg.get_payload()[1].add_related(image, "image", "png", cid=cid, filename="layers.png", disposition="inline")
    else:
        msg.add_alternative(html, subtype="html")
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as s:
        s.login(user, pw)
        refused = s.send_message(msg)
    return len(recipients()) - len(refused)
