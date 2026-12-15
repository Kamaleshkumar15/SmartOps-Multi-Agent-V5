"""SMTP transport. A failure after DATA may be ambiguous, so it is never retried automatically."""
import os
import smtplib
import ssl
from email.message import EmailMessage

class SafeRetry(Exception):
    """The SMTP server has definitely not accepted the message."""

class DeliveryUnknown(Exception):
    """Delivery may have occurred; requires reconciliation rather than resend."""

class GmailMailer:
    def __init__(self):
        self.sender=os.environ.get('GMAIL_ADDRESS','').strip()
        self.password=os.environ.get('GMAIL_APP_PASSWORD','').replace(' ','')
        if not self.sender or not self.password:
            raise ValueError('GMAIL_ADDRESS and GMAIL_APP_PASSWORD are required for email delivery')
    def send(self, recipient, subject, body, alert_id, body_html=""):
        message=EmailMessage()
        message['From']=self.sender
        message['To']=recipient
        message['Subject']=subject
        message['Message-ID']=f'<{alert_id}@allo-automation.local>'
        message.set_content(body)
        if body_html:message.add_alternative(body_html,subtype="html")
        smtp=None
        try:
            try:
                smtp=smtplib.SMTP_SSL('smtp.gmail.com',465,timeout=15,context=ssl.create_default_context())
                smtp.login(self.sender,self.password)
                code,_=smtp.mail(self.sender)
                if code!=250:
                    raise SafeRetry(f'SMTP MAIL rejected: {code}')
                code,_=smtp.rcpt(recipient)
                if code not in {250,251}:
                    raise SafeRetry(f'SMTP RCPT rejected: {code}')
            except SafeRetry:
                raise
            except (OSError,smtplib.SMTPException) as error:
                raise SafeRetry(type(error).__name__) from error
            try:
                code,_=smtp.data(message.as_bytes())
                if code!=250:
                    raise SafeRetry(f'SMTP DATA rejected: {code}')
            except smtplib.SMTPDataError as error:
                raise SafeRetry(f'SMTP DATA rejected: {error.smtp_code}') from error
            except SafeRetry:
                raise
            except (OSError,smtplib.SMTPException) as error:
                raise DeliveryUnknown(type(error).__name__) from error
        finally:
            if smtp is not None:
                try:
                    smtp.quit()
                except (OSError,smtplib.SMTPException):
                    smtp.close()

class RecordingMailer:
    is_simulated=True
    def __init__(self):
        self.messages=[]
    def send(self,recipient,subject,body,alert_id,body_html=""):
        self.messages.append(dict(recipient=recipient,subject=subject,body=body,alert_id=alert_id,body_html=body_html))
