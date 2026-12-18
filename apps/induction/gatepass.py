import io
import logging
from email.mime.image import MIMEImage
import qrcode
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.template.loader import render_to_string
from django.utils import timezone
from .models import InductionAttempt, VisitorGatePass

_log = logging.getLogger(__name__)


def _qr_png(text):
    buf = io.BytesIO()
    qrcode.make(text, box_size=9, border=2,
                error_correction=qrcode.constants.ERROR_CORRECT_Q).save(buf, 'PNG')
    return buf.getvalue()


def send_gate_pass_email(gate_pass_id):
    """Send (or re-send) the QR email. Never raises - approval must not fail because of mail."""
    try:
        gp = (VisitorGatePass.objects
              .select_related('attempt__plant', 'attempt__user_category', 'attempt__approved_by')
              .get(pk=gate_pass_id))
        a = gp.attempt
        if not a.participant_email:
            _log.warning('Gate pass %s: no participant email', gp.pass_code)
            return False
        if not getattr(settings, 'EMAIL_HOST', ''):
            _log.warning('EMAIL NOT CONFIGURED - gate pass %s email skipped', gp.pass_code)
            return False

        category = a.user_category.name or a.user_category.slug
        ctx = {'gate_pass': gp, 'attempt': a, 'category_name': category,
               'company': a.contractor_company or a.visitor_company,
               'plant_name': a.plant.name, 'qr_cid': 'gatepass_qr'}
        html = render_to_string('emails/induction/gate_pass.html', ctx)
        text = (f"Hello {a.participant_name},\n\n"
                f"Your {category} induction at {a.plant.name} is approved.\n"
                f"Gate pass ID: {gp.pass_code}\n"
                f"Show the attached QR code to security when you ENTER and again when you LEAVE.\n\n"
                f"Regards,\nEHS-360")

        msg = EmailMultiAlternatives(f'Your Gate Pass {gp.pass_code} - {a.plant.name}',
                                     text, settings.DEFAULT_FROM_EMAIL, [a.participant_email])
        msg.attach_alternative(html, 'text/html')
        msg.mixed_subtype = 'related'                       # lets the HTML reference cid: images
        img = MIMEImage(_qr_png(gp.pass_code), 'png')
        img.add_header('Content-ID', '<gatepass_qr>')
        img.add_header('Content-Disposition', 'inline', filename=f'{gp.pass_code}.png')
        msg.attach(img)
        msg.send(fail_silently=False)

        gp.email_sent_at = timezone.now()
        gp.save(update_fields=['email_sent_at'])
        return True
    except Exception:
        _log.exception('Failed to send gate pass email (id=%s)', gate_pass_id)
        return False


@receiver(post_save, sender=InductionAttempt, dispatch_uid='induction_issue_gate_pass')
def issue_gate_pass(sender, instance, raw=False, **kwargs):
    if raw or instance.approval_status != 'APPROVED' or instance.status != 'SUBMITTED':
        return
    gp, created = VisitorGatePass.objects.get_or_create(attempt=instance)
    if created:
        transaction.on_commit(lambda: send_gate_pass_email(gp.pk))
