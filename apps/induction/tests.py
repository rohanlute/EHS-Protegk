import json
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.organizations.models import Plant
from .models import (
    InductionAttempt,
    InductionQuestion,
    InductionQuestionOption,
    Language,
    PlantQRCode,
    Questionnaire,
    QuestionnairePlant,
    QuestionnaireQuestion,
    UserCategory,
)


class InductionApprovalFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.approver = get_user_model().objects.create_user(
            username='approver', password='test-password', email='approver@example.com'
        )
        cls.plant = Plant.objects.create(
            name='Test Plant', code='TEST-PLANT', address='1 Test Road',
            city='Test City', state='Test State', pincode='123456',
        )
        cls.approver.plant = cls.plant
        cls.approver.save(update_fields=['plant'])
        cls.language = Language.objects.create(code='en', name='English')
        cls.category = UserCategory.objects.create(slug='visitor', name='Visitor')
        cls.qr = PlantQRCode.objects.create(plant=cls.plant, token='test-induction-token')
        cls.questionnaire = Questionnaire.objects.create(passing_percentage=Decimal('50'))
        QuestionnairePlant.objects.create(questionnaire=cls.questionnaire, plant=cls.plant)
        cls.question = InductionQuestion.objects.create(question_text='Safety question?')
        cls.correct_option = InductionQuestionOption.objects.create(
            question=cls.question, option_text='Safe choice', is_correct=True, sort_order=1
        )
        InductionQuestionOption.objects.create(
            question=cls.question, option_text='Unsafe choice', is_correct=False, sort_order=2
        )
        QuestionnaireQuestion.objects.create(
            questionnaire=cls.questionnaire, question=cls.question,
            sequence_no=1, marks=Decimal('10'),
        )

    def create_attempt(self, **overrides):
        values = {
            'plant': self.plant,
            'qr_code': self.qr,
            'questionnaire': self.questionnaire,
            'user_category': self.category,
            'language': self.language,
            'participant_name': 'Test Visitor',
            'participant_email': 'visitor@example.com',
            'visitor_person_to_meet': self.approver.get_full_name() or self.approver.username,
            'person_to_meet_user': self.approver,
            'approval_status': 'PENDING',
        }
        values.update(overrides)
        return InductionAttempt.objects.create(**values)

    def test_portal_submission_returns_score_and_pending_approval(self):
        attempt = self.create_attempt()

        response = self.client.post(
            reverse('induction:portal_submit', args=[self.qr.token]),
            data=json.dumps({
                'attempt_uuid': str(attempt.attempt_uuid),
                'answers': {str(self.question.pk): self.correct_option.pk},
                'video_completed': True,
                'language_code': 'en',
            }),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertTrue(result['ok'])
        self.assertEqual(result['result'], 'PASS')
        self.assertEqual(result['approval_status'], 'PENDING')
        self.assertEqual(result['percentage'], '100.00')
        attempt.refresh_from_db()
        self.assertEqual(attempt.status, 'SUBMITTED')

    def test_portal_template_shows_pending_message_and_keeps_exit_hidden_for_pending(self):
        response = self.client.get(reverse('induction:portal', args=[self.qr.token]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'waiting for approval from your Person to Meet')
        self.assertContains(response, 'you will receive an email with your gate pass')
        self.assertContains(response, "r.approval_status === 'PENDING' ? ''")

    def test_approval_post_with_hidden_action_approves_attempt(self):
        attempt = self.create_attempt(status='SUBMITTED', result='PASS')
        self.client.force_login(self.approver)

        response = self.client.post(
            reverse('induction:approval_detail', args=[attempt.pk]),
            {'action': 'approve'},
        )

        self.assertRedirects(response, reverse('induction:approval_detail', args=[attempt.pk]))
        attempt.refresh_from_db()
        self.assertEqual(attempt.approval_status, 'APPROVED')
        self.assertEqual(attempt.approved_by, self.approver)
        self.assertIsNotNone(attempt.approved_at)

    def test_approval_page_has_hidden_action_and_click_processing_feedback(self):
        attempt = self.create_attempt(status='SUBMITTED', result='PASS')
        self.client.force_login(self.approver)

        response = self.client.get(reverse('induction:approval_detail', args=[attempt.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<input type="hidden" name="action" value="approve">', html=True)
        self.assertContains(response, '<input type="hidden" name="action" value="reject">', html=True)
        self.assertContains(response, 'Approving the assessment')
        self.assertContains(response, 'Rejecting the assessment')
        self.assertContains(response, 'button.disabled = true')
