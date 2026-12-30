import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.organizations.models import Location, Plant, Zone

from .forms import PermitAttachmentForm, PermitContractorForm, PermitForm
from .models import Permit, PermitQuestion, PermitSection, PermitType


class PermitSectionReorderTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username='permit-reorder',
            email='permit-reorder@example.com',
            password='test-password',
        )
        cls.permit_type = PermitType.objects.create(
            name='Test Permit',
            code='TEST_PERMIT',
        )
        cls.sections = [
            PermitSection.objects.create(
                permit_type=cls.permit_type,
                name=f'Section {index}',
                display_order=index,
            )
            for index in range(3)
        ]

    def setUp(self):
        self.client.force_login(self.user)
        self.url = reverse('permit:permit_section_reorder', args=[self.permit_type.pk])

    def test_post_persists_the_requested_section_order(self):
        requested_order = [section.pk for section in reversed(self.sections)]

        response = self.client.post(
            self.url,
            data=json.dumps({'section_ids': requested_order}),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            list(
                PermitSection.objects.filter(permit_type=self.permit_type)
                .values_list('pk', flat=True)
            ),
            requested_order,
        )

    def test_post_rejects_duplicate_section_ids_without_changing_order(self):
        original_order = [section.pk for section in self.sections]

        response = self.client.post(
            self.url,
            data=json.dumps({'section_ids': [original_order[0], original_order[0], original_order[2]]}),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            list(
                PermitSection.objects.filter(permit_type=self.permit_type)
                .values_list('pk', flat=True)
            ),
            original_order,
        )


class PermitConfiguredQuestionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username='permit-configured-questions',
            email='permit-configured-questions@example.com',
            password='test-password',
        )
        cls.plant = Plant.objects.create(
            name='Test Plant',
            code='TEST_PLANT',
            address='Test address',
            city='Test city',
            state='Test state',
            pincode='123456',
        )
        cls.user.assigned_plants.add(cls.plant)
        cls.zone = Zone.objects.create(
            plant=cls.plant,
            name='Test Zone',
            code='TEST_ZONE',
        )
        cls.location = Location.objects.create(
            zone=cls.zone,
            name='Test Location',
            code='TEST_LOCATION',
        )

        cls.first_permit_type = PermitType.objects.create(
            name='First Permit',
            code='FIRST_PERMIT',
        )
        cls.second_permit_type = PermitType.objects.create(
            name='Second Permit',
            code='SECOND_PERMIT',
        )
        first_section = PermitSection.objects.create(
            permit_type=cls.first_permit_type,
            name='Fire Safety',
        )
        second_section = PermitSection.objects.create(
            permit_type=cls.second_permit_type,
            name='Electrical Safety',
        )
        cls.required_question = PermitQuestion.objects.create(
            section=first_section,
            question_text='Fire watch assigned?',
            is_required=True,
        )
        cls.other_type_question = PermitQuestion.objects.create(
            section=second_section,
            question_text='Isolation verified?',
            is_required=True,
        )

    def test_question_fields_follow_the_selected_permit_type(self):
        form = PermitForm(
            data={'permit_type': self.first_permit_type.pk},
            user=self.user,
            include_custom_questions=True,
        )

        selected_question_name = f'question_{self.required_question.pk}'
        other_question_name = f'question_{self.other_type_question.pk}'
        self.assertTrue(form.fields[selected_question_name].required)
        self.assertFalse(form.fields[other_question_name].required)
        self.assertTrue(form.fields[other_question_name].disabled)
        self.assertEqual(
            [section['section'].name for section in form.custom_sections],
            ['Fire Safety', 'Electrical Safety'],
        )

    def test_create_page_keeps_common_sections_and_renders_configured_sections(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse('permit:permit_create'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="permitCreateForm"')
        self.assertContains(response, "getElementById('permitCreateForm')")
        self.assertContains(response, 'id="add-contractor"')
        self.assertContains(response, 'id="add-attachment"')
        self.assertContains(response, 'class="btn-delete-row"')
        for section_name in (
            'Basic Information',
            'Location',
            'Work Details',
            'Supervisor / Contractor',
            'Workers',
            'Attachments',
            'Fire Safety',
            'Electrical Safety',
        ):
            self.assertContains(response, section_name)
        self.assertContains(response, 'hazard-checkbox-grid')

    def test_location_choices_require_the_parent_location_first(self):
        form = PermitForm(user=self.user, include_custom_questions=True)

        self.assertEqual(form.fields['zone'].queryset.count(), 0)
        self.assertEqual(form.fields['location'].queryset.count(), 0)
        self.assertEqual(form.fields['sublocation'].queryset.count(), 0)
        self.assertEqual(form.fields['zone'].empty_label, 'Select plant first')
        self.assertTrue(form.fields['zone'].widget.attrs['disabled'])

        form_with_plant = PermitForm(
            data={'plant': self.plant.pk},
            user=self.user,
            include_custom_questions=True,
        )
        self.assertEqual(
            list(form_with_plant.fields['zone'].queryset),
            [self.zone],
        )
        self.assertEqual(form_with_plant.fields['location'].queryset.count(), 0)
        self.assertEqual(
            form_with_plant.location_data['zones'],
            [{'id': self.zone.pk, 'name': self.zone.name, 'plant_id': self.plant.pk}],
        )

    def test_permit_inputs_have_example_placeholders(self):
        form = PermitForm(user=self.user, include_custom_questions=True)
        contractor_form = PermitContractorForm()
        attachment_form = PermitAttachmentForm()

        self.assertEqual(
            form.fields['job_description'].widget.attrs['placeholder'],
            'e.g., Repair the conveyor belt in the production area',
        )
        self.assertEqual(
            form.fields['start_date'].widget.attrs['placeholder'],
            'e.g., 2026-12-30 14:00',
        )
        self.assertEqual(
            form.fields['hazard_risk_level'].choices[0],
            ('', 'Select risk level'),
        )
        self.assertEqual(
            form.fields[f'question_{self.required_question.pk}'].widget.attrs['placeholder'],
            'e.g., Sample answer',
        )
        self.assertEqual(
            contractor_form.fields['name'].widget.attrs['placeholder'],
            'e.g., Amit Sharma',
        )
        self.assertEqual(
            attachment_form.fields['description'].widget.attrs['placeholder'],
            'e.g., Work area risk assessment',
        )
        self.assertEqual(
            attachment_form.fields['file'].help_text,
            'Example: work-area-risk-assessment.pdf',
        )

    def test_submitted_answers_are_saved_with_the_permit(self):
        question_name = f'question_{self.required_question.pk}'
        form = self.make_permit_form(
            {
                'permit_type': self.first_permit_type.pk,
                'plant': self.plant.pk,
                'zone': self.zone.pk,
                'location': self.location.pk,
                question_name: 'Yes',
            },
            start_offset=timedelta(hours=1),
            end_offset=timedelta(hours=2),
        )
        form.instance.requester_user = self.user

        self.assertTrue(form.is_valid(), form.errors)
        permit = form.save()

        self.assertEqual(
            permit.custom_answers,
            {str(self.required_question.pk): 'Yes'},
        )

    def test_edit_page_prefills_custom_answers_and_renders_configured_sections(self):
        now = timezone.localtime(timezone.now())
        permit = Permit.objects.create(
            permit_type=self.first_permit_type,
            requester_user=self.user,
            requester_name='Permit requester',
            plant=self.plant,
            zone=self.zone,
            location=self.location,
            job_description='Inspect the work area.',
            start_date=now + timedelta(hours=1),
            end_date=now + timedelta(hours=2),
            hazards=['fire'],
            custom_answers={str(self.required_question.pk): 'Existing response'},
        )
        self.client.force_login(self.user)

        response = self.client.get(reverse('permit:permit_update', args=[permit.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="permitEditForm"')
        self.assertContains(response, 'id="add-contractor"')
        self.assertContains(response, 'id="add-attachment"')
        self.assertContains(response, 'class="btn-delete-row"')
        self.assertContains(response, 'Fire Safety')
        self.assertContains(response, 'value="Existing response"')
        self.assertContains(response, 'Basic Information')
        self.assertContains(response, 'Attachments')
        self.assertNotContains(response, 'id="plant_running"')

    def test_edit_saves_answers_and_allows_unchanged_past_start_date(self):
        now = timezone.localtime(timezone.now()).replace(second=0, microsecond=0)
        permit = Permit.objects.create(
            permit_type=self.first_permit_type,
            requester_user=self.user,
            requester_name='Permit requester',
            plant=self.plant,
            zone=self.zone,
            location=self.location,
            job_description='Inspect the work area.',
            start_date=now - timedelta(hours=1),
            end_date=now + timedelta(hours=1),
            hazards=['fire'],
            custom_answers={
                str(self.required_question.pk): 'Original response',
                str(self.other_type_question.pk): 'Retained response',
            },
        )
        data = {
            'permit_type': self.first_permit_type.pk,
            'plant': self.plant.pk,
            'zone': self.zone.pk,
            'location': self.location.pk,
            'job_description': 'Updated work description.',
            'start_date': permit.start_date.strftime('%Y-%m-%dT%H:%M'),
            'end_date': permit.end_date.strftime('%Y-%m-%dT%H:%M'),
            'priority': 'medium',
            'hazards': ['fire'],
            f'question_{self.required_question.pk}': 'Updated response',
        }
        form = PermitForm(
            data=data,
            instance=permit,
            user=self.user,
            include_custom_questions=True,
        )

        self.assertTrue(form.is_valid(), form.errors)
        updated_permit = form.save()

        self.assertEqual(
            updated_permit.custom_answers,
            {
                str(self.required_question.pk): 'Updated response',
                str(self.other_type_question.pk): 'Retained response',
            },
        )
        self.assertEqual(updated_permit.start_date, permit.start_date)

    def test_start_date_cannot_be_in_the_past(self):
        form = self.make_permit_form(
            {
                'permit_type': self.first_permit_type.pk,
                'plant': self.plant.pk,
                'zone': self.zone.pk,
                'location': self.location.pk,
                f'question_{self.required_question.pk}': 'Yes',
            },
            start_offset=-timedelta(hours=1),
            end_offset=timedelta(hours=1),
        )

        self.assertFalse(form.is_valid())
        self.assertIn(
            'Start date and time cannot be in the past.',
            form.errors['start_date'],
        )

    def test_end_date_cannot_be_before_start_date(self):
        form = self.make_permit_form(
            {
                'permit_type': self.first_permit_type.pk,
                'plant': self.plant.pk,
                'zone': self.zone.pk,
                'location': self.location.pk,
                f'question_{self.required_question.pk}': 'Yes',
            },
            start_offset=timedelta(hours=2),
            end_offset=timedelta(hours=1),
        )

        self.assertFalse(form.is_valid())
        self.assertIn(
            'End date cannot be before start date.',
            form.errors['end_date'],
        )

    def make_permit_form(self, data, start_offset, end_offset):
        now = timezone.localtime(timezone.now())
        data.update({
            'job_description': 'Inspect the work area.',
            'start_date': (now + start_offset).strftime('%Y-%m-%dT%H:%M'),
            'end_date': (now + end_offset).strftime('%Y-%m-%dT%H:%M'),
            'priority': 'medium',
            'hazards': ['fire'],
        })
        return PermitForm(
            data=data,
            user=self.user,
            include_custom_questions=True,
        )
