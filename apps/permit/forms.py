from datetime import datetime
from django import forms
from django.db.models import Q
from django.forms import inlineformset_factory
from django.utils import timezone
from .models import *
from apps.organizations.models import Plant, Zone, Location, SubLocation


# ==============================================================================
# PERMIT FORM
# ==============================================================================

class PermitForm(forms.ModelForm):

    HAZARD_CHOICES = [
        ('fire', 'Fire'),
        ('gas', 'Gas'),
        ('fall', 'Fall'),
        ('electrical', 'Electrical'),
        ('chemical', 'Chemical'),
        ('noise', 'Noise'),
    ]

    hazards = forms.MultipleChoiceField(
        choices=HAZARD_CHOICES,
        widget=forms.CheckboxSelectMultiple,
        required=False
    )

    class Meta:
        model = Permit
        exclude = [
            'permit_number',
            'requester_user',
            'requester_name',
            'created_at',
            'updated_at',
            'status',
            'employees_count',
            'custom_answers',
        ]

        widgets = {
            'start_date': forms.DateTimeInput(
                format='%Y-%m-%dT%H:%M',
                attrs={
                    'type': 'datetime-local',
                    'placeholder': 'e.g., 2026-12-30 14:00',
                },
            ),
            'end_date': forms.DateTimeInput(
                format='%Y-%m-%dT%H:%M',
                attrs={
                    'type': 'datetime-local',
                    'placeholder': 'e.g., 2026-12-30 16:00',
                },
            ),
            'job_description': forms.Textarea(attrs={
                'rows': 3,
                'placeholder': 'e.g., Repair the conveyor belt in the production area',
            }),
            'safety_measures': forms.Textarea(attrs={
                'rows': 3,
                'placeholder': 'e.g., Isolate the equipment and wear the required PPE',
            }),
            'contractor_company': forms.TextInput(attrs={
                'placeholder': 'e.g., ABC Engineering Pvt. Ltd.',
            }),
            'reporting_engineer': forms.TextInput(attrs={
                'placeholder': 'e.g., Amit Kumar',
            }),
            'supervisor_name': forms.TextInput(attrs={
                'placeholder': 'e.g., Rajesh Sharma',
            }),
            'contact_number': forms.TextInput(attrs={
                'placeholder': 'e.g., 9876543210',
            }),
            'rejection_reason': forms.Textarea(attrs={'rows': 2}),
            'close_out_notes': forms.Textarea(attrs={'rows': 2}),
        }

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        self.include_custom_questions = kwargs.pop('include_custom_questions', False)
        super().__init__(*args, **kwargs)

        self.custom_sections = []
        self.location_data = {'zones': [], 'locations': [], 'sublocations': []}

        if self.include_custom_questions:
            for field_name in (
                'plant_running',
                'equipment_isolated',
                'valves_closed',
                'equipment_drained',
                'equipment_disconnected',
                'pipeline_depressurized',
                'pipeline_drained',
                'pipeline_purged',
                'pipeline_ventilated',
                'electrical_earthing',
                'area_protected',
                'gas_test',
                'gas_test_value',
                'spillage_removed',
                'ppe_safety_shoe',
                'ppe_helmet',
                'ppe_safety_belt',
                'ppe_gloves',
                'ppe_respiratory',
                'ppe_ear',
                'ppe_eye',
                'ppe_other',
                'ppe_other_specify',
                'electrical_clearance',
                'ventilation_adequate',
                'fire_extinguishers',
                'fire_extinguishers_details',
                'grinder_guard',
                'welding_elcb',
                'gas_cutting_fba',
                'gas_hosepipe',
                'cylinder_key',
                'esi_insurance',
            ):
                self.fields.pop(field_name, None)

        if self.include_custom_questions and 'permit_type' in self.fields:
            permit_types = PermitType.objects.filter(is_active=True)
            if self.instance.pk and self.instance.permit_type_id:
                permit_types = permit_types | PermitType.objects.filter(
                    pk=self.instance.permit_type_id
                )
            self.fields['permit_type'].queryset = permit_types
            self.fields['permit_type'].required = True
            self.fields['permit_type'].empty_label = 'Select permit type'
            self.fields['plant'].empty_label = 'Select plant'
            self.fields['zone'].empty_label = 'Select plant first'
            self.fields['location'].empty_label = 'Select zone first'
            self.fields['sublocation'].empty_label = 'Select location first'
            self.fields['zone'].widget.attrs['disabled'] = True
            self.fields['location'].widget.attrs['disabled'] = True
            self.fields['sublocation'].widget.attrs['disabled'] = True
            self.fields['department'].empty_label = 'Select Department'
            self.fields['hazard_risk_level'].choices = [
                ('', 'Select risk level'),
                *Permit.HAZARD_RISK_LEVEL_CHOICES,
            ]
            self.fields['start_date'].help_text = 'Example: 2026-12-30 14:00'
            self.fields['end_date'].help_text = 'Example: 2026-12-30 16:00'

        # Pre-fill hazards
        if self.instance and self.instance.pk and self.instance.hazards:
            self.initial['hazards'] = self.instance.hazards

        if user:
            plant_queryset = (
                user.assigned_plants.all()
                | (Plant.objects.filter(id=user.plant_id) if user.plant_id else Plant.objects.none())
            )
            if self.include_custom_questions and self.instance.pk and self.instance.plant_id:
                plant_queryset = plant_queryset | Plant.objects.filter(
                    pk=self.instance.plant_id
                )
            self.fields['plant'].queryset = plant_queryset.distinct()

        # Keep the location options limited to the selected parent at each step.
        if self.include_custom_questions:
            plant_id = self._form_value('plant')
            zone_id = self._form_value('zone')
            location_id = self._form_value('location')
            self.fields['zone'].queryset = (
                Zone.objects.filter(plant_id=plant_id)
                if plant_id else Zone.objects.none()
            )
            self.fields['location'].queryset = (
                Location.objects.filter(zone_id=zone_id, zone__plant_id=plant_id)
                if plant_id and zone_id else Location.objects.none()
            )
            self.fields['sublocation'].queryset = (
                SubLocation.objects.filter(
                    location_id=location_id,
                    location__zone_id=zone_id,
                    location__zone__plant_id=plant_id,
                )
                if plant_id and zone_id and location_id else SubLocation.objects.none()
            )
            self.location_data = self._get_location_data()
        # Dynamic dropdowns for the existing permit edit form.
        elif self.instance.pk:
            self.fields['zone'].queryset = Zone.objects.filter(plant=self.instance.plant)
            self.fields['location'].queryset = Location.objects.filter(zone=self.instance.zone)
            self.fields['sublocation'].queryset = SubLocation.objects.filter(location=self.instance.location)
        else:
            plant_id = self.data.get('plant')
            zone_id = self.data.get('zone')
            location_id = self.data.get('location')

            if plant_id:
                self.fields['zone'].queryset = Zone.objects.filter(plant_id=plant_id)

            if zone_id:
                self.fields['location'].queryset = Location.objects.filter(zone_id=zone_id)

            if location_id:
                self.fields['sublocation'].queryset = SubLocation.objects.filter(location_id=location_id)

        if self.include_custom_questions:
            self._add_custom_question_fields()

    def _form_value(self, field_name):
        if self.is_bound:
            raw_value = self.data.get(field_name)
        else:
            raw_value = getattr(self.instance, f'{field_name}_id', None)
        try:
            return int(raw_value) if raw_value else None
        except (TypeError, ValueError):
            return None

    def _get_location_data(self):
        plant_ids = self.fields['plant'].queryset.values_list('pk', flat=True)
        return {
            'zones': list(
                Zone.objects.filter(plant_id__in=plant_ids)
                .order_by('name')
                .values('id', 'name', 'plant_id')
            ),
            'locations': list(
                Location.objects.filter(zone__plant_id__in=plant_ids)
                .order_by('name')
                .values('id', 'name', 'zone_id')
            ),
            'sublocations': list(
                SubLocation.objects.filter(location__zone__plant_id__in=plant_ids)
                .order_by('name')
                .values('id', 'name', 'location_id')
            ),
        }

    def clean(self):
        cleaned_data = super().clean()
        if self.include_custom_questions:
            start_date = cleaned_data.get('start_date')
            existing_start_date = self.instance.start_date
            start_date_changed = not self.instance.pk
            if self.instance.pk:
                start_date_changed = (
                    start_date is None
                    or existing_start_date is None
                    or start_date.replace(second=0, microsecond=0)
                    != existing_start_date.replace(second=0, microsecond=0)
                )
            if start_date and start_date_changed and start_date < timezone.now():
                self.add_error(
                    'start_date',
                    'Start date and time cannot be in the past.',
                )
        return cleaned_data

    def _add_custom_question_fields(self):
        permit_type_id = None
        raw_permit_type_id = (
            self.data.get('permit_type') if self.is_bound else
            self.initial.get('permit_type', self.instance.permit_type_id)
        )
        try:
            permit_type_id = int(raw_permit_type_id)
        except (TypeError, ValueError):
            pass

        common_section_names = {
            'basic information',
            'location',
            'work details',
            'supervisor / contractor',
            'workers',
            'attachments',
        }
        sections_by_id = {}
        configured_type_filter = Q(permit_type__is_active=True)
        if self.instance.pk and self.instance.permit_type_id:
            configured_type_filter |= Q(permit_type_id=self.instance.permit_type_id)
        configured_sections = (
            PermitSection.objects
            .filter(configured_type_filter, is_active=True)
            .select_related('permit_type')
            .order_by('permit_type__name', 'display_order', 'id')
        )
        for section in configured_sections:
            normalized_name = ' '.join(
                section.name.casefold().replace('/', ' / ').split()
            )
            if normalized_name in common_section_names:
                continue
            section_data = {
                'permit_type': section.permit_type,
                'section': section,
                'questions': [],
            }
            sections_by_id[section.pk] = section_data
            self.custom_sections.append(section_data)

        question_type_filter = Q(section__permit_type__is_active=True)
        if self.instance.pk and self.instance.permit_type_id:
            question_type_filter |= Q(
                section__permit_type_id=self.instance.permit_type_id
            )
        questions = (
            PermitQuestion.objects
            .filter(
                question_type_filter,
                section__is_active=True,
                is_active=True,
            )
            .select_related('section', 'section__permit_type')
            .order_by(
                'section__permit_type__name',
                'section__display_order',
                'section__id',
                'created_at',
                'id',
            )
        )

        for question in questions:
            if question.section_id not in sections_by_id:
                continue

            field_name = f'question_{question.pk}'
            is_selected_type = question.section.permit_type_id == permit_type_id
            required = (
                question.is_required
                and is_selected_type
            )
            self.fields[field_name] = self._question_field(question, required)
            self.fields[field_name].disabled = not is_selected_type

            if (
                not self.is_bound
                and self.instance.pk
                and str(question.pk) in (self.instance.custom_answers or {})
            ):
                answer = self.instance.custom_answers[str(question.pk)]
                if question.field_type == 'datetime' and isinstance(answer, str):
                    try:
                        answer = datetime.fromisoformat(answer)
                    except ValueError:
                        pass
                    else:
                        if timezone.is_aware(answer):
                            answer = timezone.localtime(answer)
                        answer = answer.strftime('%Y-%m-%dT%H:%M')
                self.initial[field_name] = answer

            sections_by_id[question.section_id]['questions'].append({
                'question': question,
                'field': self[field_name],
                'required': question.is_required,
            })

    @staticmethod
    def _question_field(question, required):
        attrs = {'class': 'form-control'}
        field_type = question.field_type

        if field_type == 'textarea':
            return forms.CharField(
                label=question.question_text,
                required=required,
                help_text=question.help_text,
                widget=forms.Textarea(attrs={
                    **attrs,
                    'rows': 3,
                    'placeholder': 'e.g., Work area inspected and barricaded',
                }),
            )
        if field_type == 'number':
            return forms.DecimalField(
                label=question.question_text,
                required=required,
                help_text=question.help_text or 'Example: 25',
                widget=forms.NumberInput({
                    **attrs,
                    'placeholder': 'e.g., 25',
                }),
            )
        if field_type == 'date':
            return forms.DateField(
                label=question.question_text,
                required=required,
                help_text=question.help_text or 'Example: 2026-12-30',
                widget=forms.DateInput(attrs={
                    **attrs,
                    'type': 'date',
                    'placeholder': 'e.g., 2026-12-30',
                }),
            )
        if field_type == 'datetime':
            return forms.DateTimeField(
                label=question.question_text,
                required=required,
                help_text=question.help_text or 'Example: 2026-12-30 14:00',
                input_formats=['%Y-%m-%dT%H:%M'],
                widget=forms.DateTimeInput(
                    format='%Y-%m-%dT%H:%M',
                    attrs={
                        **attrs,
                        'type': 'datetime-local',
                        'placeholder': 'e.g., 2026-12-30 14:00',
                    }
                ),
            )
        if field_type == 'checkbox':
            return forms.BooleanField(
                label=question.question_text,
                required=required,
                help_text=question.help_text,
                widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            )

        if field_type in ('yes_no', 'yes_no_na'):
            choices = [('yes', 'Yes'), ('no', 'No')]
            if field_type == 'yes_no_na':
                choices.append(('na', 'Not Applicable'))
        elif field_type in PermitQuestion.OPTION_FIELD_TYPES:
            choices = [(option, option) for option in question.options]
        else:
            choices = None

        if field_type == 'multiselect':
            example_option = choices[0][1] if choices else 'an option'
            return forms.MultipleChoiceField(
                label=question.question_text,
                choices=choices,
                required=required,
                help_text=question.help_text or f'Example selection: {example_option}',
                widget=forms.SelectMultiple(attrs={
                    'class': 'form-select',
                    'title': f'Example selection: {example_option}',
                }),
            )
        if field_type == 'radio':
            return forms.ChoiceField(
                label=question.question_text,
                choices=choices,
                required=required,
                help_text=question.help_text,
                widget=forms.RadioSelect,
            )
        if choices is not None:
            example = choices[0][1] if choices else 'an answer'
            choices = [('', f'Select an answer (e.g., {example})')] + choices
            return forms.ChoiceField(
                label=question.question_text,
                choices=choices,
                required=required,
                help_text=question.help_text,
                widget=forms.Select(attrs={'class': 'form-select'}),
            )

        return forms.CharField(
            label=question.question_text,
            required=required,
            help_text=question.help_text,
            widget=forms.TextInput(attrs={
                **attrs,
                'placeholder': 'e.g., Sample answer',
            }),
        )

    def save(self, commit=True):
        original_permit_type_id = self.instance.permit_type_id
        existing_custom_answers = self.instance.custom_answers or {}
        instance = super().save(commit=False)
        if self.include_custom_questions:
            permit_type = self.cleaned_data.get('permit_type')
            answers = (
                dict(existing_custom_answers)
                if permit_type and permit_type.pk == original_permit_type_id
                else {}
            )
            answers.update({
                str(question.pk): self._json_safe_value(
                    self.cleaned_data.get(f'question_{question.pk}')
                )
                for question in PermitQuestion.objects.filter(
                    section__permit_type=permit_type,
                    section__is_active=True,
                    is_active=True,
                )
            } if permit_type else {})
            instance.custom_answers = answers

        if commit:
            instance.save()
            self.save_m2m()
        return instance

    @staticmethod
    def _json_safe_value(value):
        if hasattr(value, 'isoformat'):
            return value.isoformat()
        if value is None or isinstance(value, (str, bool, int, float, list)):
            return value
        return str(value)

    def clean_hazards(self):
        hazards = self.cleaned_data.get('hazards') 
        if not hazards:
            raise forms.ValidationError("Please select at least one hazard.")
        return hazards


# PERMIT SECTION FORM
class PermitSectionForm(forms.ModelForm):
    class Meta:
        model = PermitSection
        fields = [
            'name',
            'description',
            'is_active',
        ]

        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter section name'
            }),

            'description': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Enter section description'
            }),

            'is_active': forms.CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields['name'].required = True


# PERMIT QUESTION FORM
class PermitQuestionForm(forms.ModelForm):

    options_text = forms.CharField(
        required=False,
        label="Question Options",
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 4,
            'placeholder': (
                'Enter one option per line.\n'
                'Example:\n'
                'Yes\n'
                'No\n'
                'Not Applicable'
            )
        }),
        help_text="Enter one option per line. Used for Dropdown, Radio and Multiple Select."
    )

    class Meta:
        model = PermitQuestion

        fields = [
            'question_text',
            'field_type',
            'is_required',
            'help_text',
            'is_active',
        ]

        widgets = {
            'question_text': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 2,
                'placeholder': 'Enter question'
            }),

            'field_type': forms.Select(attrs={
                'class': 'form-select'
            }),

            'is_required': forms.CheckboxInput(attrs={
                'class': 'form-check-input'
            }),

            'help_text': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Optional instructions for the user'
            }),

            'is_active': forms.CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields['question_text'].required = True
        # Populate options when editing an existing question
        if self.instance and self.instance.pk:
            self.initial['options_text'] = '\n'.join(
                self.instance.options or []
            )

    def clean(self):
        cleaned_data = super().clean()
        field_type = cleaned_data.get('field_type')
        options_text = cleaned_data.get('options_text', '')

        options = [
            option.strip()
            for option in options_text.splitlines()
            if option.strip()
        ]

        if field_type in PermitQuestion.OPTION_FIELD_TYPES:
            if not options:
                self.add_error('options_text', 'Please enter at least one option.')
            elif len({option.casefold() for option in options}) != len(options):
                self.add_error('options_text', 'Duplicate options are not allowed.')
            cleaned_data['options'] = options
        else:
            cleaned_data['options'] = []

        return cleaned_data

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.options = self.cleaned_data.get('options', [])
        if commit:
            instance.full_clean()
            instance.save()
            self.save_m2m()

        return instance

PermitQuestionFormSet = inlineformset_factory(
    PermitSection,
    PermitQuestion,
    form=PermitQuestionForm,
    extra=1,
    can_delete=True,
    validate_min=False,
)

class PermitExtensionRequestForm(forms.ModelForm):
    class Meta:
        model = PermitExtension
        fields = ['new_end_date', 'reason']
        widgets = {
            'new_end_date': forms.DateTimeInput(attrs={
                'type': 'datetime-local',
                'class': 'form-control',
                'placeholder': 'e.g., 2026-12-30 16:00',
            }),
            'reason': forms.Textarea(
                attrs={'rows': 4, 'class': 'form-control', 'placeholder': 'Enter reason for extension'}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['new_end_date'].input_formats = ['%Y-%m-%dT%H:%M']


class PermitClosureForm(forms.ModelForm):
    class Meta:
        model = PermitClosure
        exclude = ['permit', 'closed_by', 'closed_at']
        widgets = {
            'actual_end_date': forms.DateTimeInput(
                attrs={
                    'type': 'datetime-local',
                    'class': 'form-control',
                    'placeholder': 'e.g., 2026-12-30 16:00',
                }
            ),
            'work_status': forms.Select(attrs={'class': 'form-control'}),
            'work_summary': forms.Textarea(attrs={'rows': 4, 'class': 'form-control'}),
            'issues_encountered': forms.Textarea(attrs={'rows': 3, 'class': 'form-control'}),
            'closure_comments': forms.Textarea(attrs={'rows': 3, 'class': 'form-control'}),
            'contractor_signature': forms.HiddenInput(),
            'safety_signature': forms.HiddenInput(),
            'area_inspected': forms.CheckboxInput(attrs={'class': 'checklist-checkbox'}),
            'fire_watch_completed': forms.CheckboxInput(attrs={'class': 'checklist-checkbox'}),
            'equipment_isolated': forms.CheckboxInput(attrs={'class': 'checklist-checkbox'}),
            'hazards_removed': forms.CheckboxInput(attrs={'class': 'checklist-checkbox'}),
            'barriers_removed': forms.CheckboxInput(attrs={'class': 'checklist-checkbox'}),
            'no_incidents': forms.CheckboxInput(attrs={'class': 'checklist-checkbox'}),
            'area_clean': forms.CheckboxInput(attrs={'class': 'checklist-checkbox'}),
            'systems_operational': forms.CheckboxInput(attrs={'class': 'checklist-checkbox'}),
        }

    def __init__(self, *args, **kwargs):
        self.permit = kwargs.pop('permit', None)
        super().__init__(*args, **kwargs)
        self.fields['actual_end_date'].input_formats = ['%Y-%m-%dT%H:%M']
        self.fields['work_status'].choices = [('', 'Select Status')] + list(self.fields['work_status'].choices)

    def clean(self):
        cleaned_data = super().clean()
        checklist_fields = [
            'area_inspected',
            'fire_watch_completed',
            'equipment_isolated',
            'hazards_removed',
            'barriers_removed',
            'no_incidents',
            'area_clean',
            'systems_operational',
        ]

        for field_name in checklist_fields:
            if not cleaned_data.get(field_name):
                self.add_error(field_name, "This checklist item must be confirmed before closing the permit.")

        if not cleaned_data.get('contractor_signature'):
            self.add_error('contractor_signature', "Contractor signature is required.")
        if not cleaned_data.get('safety_signature'):
            self.add_error('safety_signature', "Safety officer signature is required.")

        actual_end_date = cleaned_data.get('actual_end_date')
        if actual_end_date:
            if actual_end_date > timezone.now():
                self.add_error('actual_end_date', "Actual completion cannot be in the future.")
            if self.permit and self.permit.start_date and actual_end_date < self.permit.start_date:
                self.add_error('actual_end_date', "Actual completion cannot be before the permit start date.")

        return cleaned_data
    
# CONTRACTOR FORM
class PermitContractorForm(forms.ModelForm):
    class Meta:
        model = PermitContractor
        fields = ['name', 'trade', 'id_number', 'esi_number', 'contact_number']

        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'e.g., Amit Sharma'}),
            'trade': forms.TextInput(attrs={'placeholder': 'e.g., Welder'}),
            'id_number': forms.TextInput(attrs={'placeholder': 'e.g., EMP-001'}),
            'esi_number': forms.TextInput(attrs={'placeholder': 'e.g., ESI123456789'}),
            'contact_number': forms.TextInput(attrs={'placeholder': 'e.g., 9876543210'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for field in self.fields.values():
            field.required = False

# CONTRACTOR FORMSET
PermitContractorFormSet = inlineformset_factory(
    Permit,
    PermitContractor,
    form=PermitContractorForm,
    extra=1,
    can_delete=True,
    validate_min=False
)

# ATTACHMENT FORM
class PermitAttachmentForm(forms.ModelForm):
    class Meta:
        model = PermitAttachment
        fields = ['file', 'description']
        widgets = {
            'description': forms.TextInput(attrs={
                'placeholder': 'e.g., Work area risk assessment',
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields['file'].required = False
        self.fields['description'].required = False

    def clean(self):
        cleaned_data = super().clean()

        file = cleaned_data.get('file')
        description = cleaned_data.get('description')

        if not file and not description:
            self.cleaned_data = {}
            self._errors = {}
            return cleaned_data

        return cleaned_data
        
# ATTACHMENT FORMSET
PermitAttachmentFormSet = inlineformset_factory(
    Permit,
    PermitAttachment,
    form=PermitAttachmentForm,
    extra=1,
    can_delete=True
)
