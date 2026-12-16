import datetime as _dt
import os
from datetime import timedelta
from urllib import request
from urllib.parse import urlencode
from .pdf_generators import generate_session_pdf, generate_tbt_summary_pdf
from apps.organizations.models import Department, Location, Plant, SubLocation, Zone
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.files.storage import FileSystemStorage
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.db.models.functions import TruncMonth
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from datetime import timedelta
from django.shortcuts import get_object_or_404, redirect, render
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from .forms import *
from .models import *

DASH_COMPLETION_TARGET = 90  # % target for completion rate
DASH_ATTENDANCE_TARGET = 85  # % target for attendance


def _int_or_none(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _date_or_none(value):
    try:
        return _dt.date.fromisoformat(value) if value else None
    except ValueError:
        return None


def _pct(part, whole):
    return round(part / whole * 100, 1) if whole else 0


@login_required
def toolbox_dashboard(request):
    """Toolbox Talk analytics dashboard."""

    user = request.user
    g = request.GET
    today = timezone.localdate()

    plant_id = _int_or_none(g.get("plant"))
    department_id = _int_or_none(g.get("department"))
    category_id = _int_or_none(g.get("category"))
    trainer_id = _int_or_none(g.get("trainer"))
    status = g.get("status") or ""
    from_date = _date_or_none(g.get("from_date"))
    to_date = _date_or_none(g.get("to_date"))

    # ------------------------------------------------------------------
    # 1. Access control + filters
    # ------------------------------------------------------------------
    qs = ToolboxTalkSessionPlan.objects.all()
    if not (user.is_superuser or getattr(user, "is_admin_user", False)):
        if hasattr(user, "get_all_plants"):
            qs = qs.filter(plants__in=user.get_all_plants())
        else:
            qs = qs.none()
    qs = ToolboxTalkSessionPlan.objects.filter(id__in=qs.values("id"))  # de-duplicate

    if plant_id:
        qs = qs.filter(plants__id=plant_id)
    if department_id:
        qs = qs.filter(department_id=department_id)
    if category_id:
        qs = qs.filter(category_id=category_id)
    if trainer_id:
        qs = qs.filter(trainers__id=trainer_id)
    if status:
        qs = qs.filter(status=status)
    if from_date:
        qs = qs.filter(planned_date__gte=from_date)
    if to_date:
        qs = qs.filter(planned_date__lte=to_date)
    qs = ToolboxTalkSessionPlan.objects.filter(
        id__in=qs.values("id")
    )  # final, duplicate-free

    # ------------------------------------------------------------------
    # 2. KPI numbers
    # ------------------------------------------------------------------
    counts = {
        r["status"]: r["c"]
        for r in qs.values("status").annotate(c=Count("id")).order_by()
    }
    total = sum(counts.values())
    planned = counts.get("PLANNED", 0)
    completed = counts.get("COMPLETED", 0)
    cancelled = counts.get("CANCELLED", 0)
    overdue = qs.filter(status="PLANNED", planned_date__lt=today).count()
    on_time = max(planned - overdue, 0)
    completion_pct = _pct(completed, total)

    # ------------------------------------------------------------------
    # 3. Attendance (one query, computed in python)
    # ------------------------------------------------------------------
    att_qs = (
        qs.filter(attendance__isnull=False)
        .annotate(
            present_count=Count(
                "attendance__attendees", filter=Q(attendance__attendees__present=True)
            )
        )
        .order_by("planned_date")
    )
    expected_sum = present_sum = absent_sum = capped_sum = 0
    att_month = {}  # 'YYYY-MM' -> [expected, present(capped)]
    for s in att_qs:
        exp = s.expected_participants or 0
        pre = s.present_count or 0
        capped = min(pre, exp)  # a session cannot exceed 100%
        expected_sum += exp
        present_sum += pre  # real headcount
        capped_sum += capped
        absent_sum += max(exp - pre, 0)
        k = s.planned_date.strftime("%Y-%m")
        a_m = att_month.setdefault(k, [0, 0])
        a_m[0] += exp
        a_m[1] += capped
    avg_attendance_pct = _pct(capped_sum, expected_sum)

    # ------------------------------------------------------------------
    # 4. Monthly trend (all months in the filtered data)
    # ------------------------------------------------------------------
    month_map = {}
    for r in (
        qs.annotate(m=TruncMonth("planned_date"))
        .values("m")
        .annotate(
            total=Count("id"), completed=Count("id", filter=Q(status="COMPLETED"))
        )
        .order_by("m")
    ):
        month_map[r["m"].strftime("%Y-%m")] = {
            "label": r["m"].strftime("%b %Y"),
            "total": r["total"],
            "completed": r["completed"],
        }
    keys = sorted(month_map)
    trend = {
        "labels": [month_map[k]["label"] for k in keys],
        "total": [month_map[k]["total"] for k in keys],
        "completion": [
            _pct(month_map[k]["completed"], month_map[k]["total"]) for k in keys
        ],
        "attendance": [
            _pct(att_month[k][1], att_month[k][0])
            if k in att_month and att_month[k][0]
            else None
            for k in keys
        ],
    }
    peak_total, peak_label = 0, "-"
    for k in keys:
        if month_map[k]["total"] > peak_total:
            peak_total, peak_label = month_map[k]["total"], month_map[k]["label"]

    # ------------------------------------------------------------------
    # 5. Breakdowns
    # ------------------------------------------------------------------
    cat_rows = list(
        qs.values("category__category_name")
        .annotate(
            total=Count("id"), completed=Count("id", filter=Q(status="COMPLETED"))
        )
        .order_by("-total")[:8]
    )

    dept_rows = list(
        qs.values("department__name").annotate(total=Count("id")).order_by("-total")[:8]
    )

    plant_rows = list(
        Plant.objects.filter(toolbox_session_plans__in=qs)
        .annotate(
            total=Count("toolbox_session_plans", distinct=True),
            completed=Count(
                "toolbox_session_plans",
                filter=Q(toolbox_session_plans__status="COMPLETED"),
                distinct=True,
            ),
        )
        .order_by("-total")[:8]
    )

    trainer_rows = list(
        User.objects.filter(toolbox_trainer_sessions__in=qs)
        .annotate(
            total=Count("toolbox_trainer_sessions", distinct=True),
            completed=Count(
                "toolbox_trainer_sessions",
                filter=Q(toolbox_trainer_sessions__status="COMPLETED"),
                distinct=True,
            ),
        )
        .order_by("-total")[:8]
    )

    # workflow pipeline (assignment status by role)
    status_order = ["PENDING", "ACCEPTED", "IN_PROGRESS", "COMPLETED", "REJECTED"]
    pipe = {
        "TRAINER": {s: 0 for s in status_order},
        "INCHARGE": {s: 0 for s in status_order},
    }
    for r in (
        ToolboxSessionAssignment.objects.filter(session__in=qs)
        .values("role", "status")
        .annotate(c=Count("id"))
        .order_by()
    ):
        if r["role"] in pipe and r["status"] in pipe[r["role"]]:
            pipe[r["role"]][r["status"]] = r["c"]

    # ------------------------------------------------------------------
    # 6. Lists
    # ------------------------------------------------------------------
    overdue_list = list(
        qs.filter(status="PLANNED", planned_date__lt=today)
        .select_related("topic", "department")
        .prefetch_related("trainers")
        .order_by("planned_date")[:8]
    )
    for s in overdue_list:
        names = [t.get_full_name() or t.username for t in s.trainers.all()]
        s.trainer_names = ", ".join(names) or "Unassigned"
        s.initials = names[0][:2] if names else "--"
        s.days_overdue = (today - s.planned_date).days

    recent = list(
        qs.select_related("topic", "category", "department")
        .prefetch_related("plants", "trainers")
        .annotate(
            present_count=Count(
                "attendance__attendees", filter=Q(attendance__attendees__present=True)
            )
        )
        .order_by("-planned_date", "-created_at")[:10]
    )
    for s in recent:
        s.att_pct = (
            min(_pct(s.present_count, s.expected_participants), 100)
            if hasattr(s, "attendance")
            else None
        )
        s.is_overdue = s.status == "PLANNED" and s.planned_date < today

    # ------------------------------------------------------------------
    # 7. Chart payload (json_script in template)
    # ------------------------------------------------------------------
    chart_data = {
        "status": [completed, on_time, overdue, cancelled],
        "attendance": [present_sum, absent_sum],
        "trend": trend,
        "attendance_target": DASH_ATTENDANCE_TARGET,
        "department": {
            "labels": [r["department__name"] or "N/A" for r in dept_rows],
            "total": [r["total"] for r in dept_rows],
        },
        "plant": {
            "labels": [p.name for p in plant_rows],
            "total": [p.total for p in plant_rows],
        },
        "category": {
            "labels": [r["category__category_name"] for r in cat_rows],
            "total": [r["total"] for r in cat_rows],
            "completed": [r["completed"] for r in cat_rows],
        },
        "pipeline": {
            "labels": ["Pending", "Accepted", "In Progress", "Completed", "Rejected"],
            "trainer": [pipe["TRAINER"][s] for s in status_order],
            "incharge": [pipe["INCHARGE"][s] for s in status_order],
        },
        "trainer": {
            "labels": [t.get_full_name() or t.username for t in trainer_rows],
            "completed": [t.completed for t in trainer_rows],
            "pending": [t.total - t.completed for t in trainer_rows],
        },
    }

    # pdf export keeps the same filters
    pdf_params = {
        k: v
        for k, v in {
            "plant": plant_id,
            "department": department_id,
            "category": category_id,
            "trainer": trainer_id,
            "status": status,
            "from_date": g.get("from_date"),
            "to_date": g.get("to_date"),
        }.items()
        if v
    }

    if from_date or to_date:
        period_label = f"{from_date or 'Start'} to {to_date or 'Today'}"
    else:
        period_label = "All Time"

    context = {
        # filter dropdowns
        "plants": Plant.objects.filter(is_active=True).order_by("name"),
        "departments": Department.objects.filter(is_active=True).order_by("name"),
        "categories": ToolboxTalkCategory.objects.filter(is_active=True).order_by(
            "category_name"
        ),
        "trainers": (
            User.objects.filter(toolbox_trainer_sessions__isnull=False)
            .distinct()
            .order_by("first_name", "last_name")
        ),
        "statuses": ToolboxTalkSessionPlan.STATUS_CHOICES,
        "selected_plant": plant_id,
        "selected_department": department_id,
        "selected_category": category_id,
        "selected_trainer": trainer_id,
        "selected_status": status,
        "from_date": g.get("from_date", ""),
        "to_date": g.get("to_date", ""),
        "period_label": period_label,
        "pdf_query": urlencode(pdf_params),
        # stat tiles / blocks
        "total_sessions": total,
        "planned_sessions": planned,
        "completed_sessions": completed,
        "cancelled_sessions": cancelled,
        "overdue_count": overdue,
        "on_time_count": on_time,
        "completion_pct": completion_pct,
        "completion_target": DASH_COMPLETION_TARGET,
        "completion_ok": completion_pct >= DASH_COMPLETION_TARGET,
        "avg_attendance_pct": avg_attendance_pct,
        "attendance_target": DASH_ATTENDANCE_TARGET,
        "attendance_ok": avg_attendance_pct >= DASH_ATTENDANCE_TARGET,
        "total_present": present_sum,
        "total_expected": expected_sum,
        "total_absent": absent_sum,
        # trend pills
        "peak_total": peak_total,
        "peak_label": peak_label,
        "trend_points": len(keys),
        # lists
        "overdue_list": overdue_list,
        "recent_sessions": recent,
        # charts
        "chart_data": chart_data,
    }
    return render(request, "toolbox_talk/toolbox_dashboard.html", context)


def toolbox_category_create(request):
    # FORM SUBMIT
    if request.method == "POST":

        form = ToolboxTalkCategoryForm(request.POST)

        # VALIDATION
        if form.is_valid():

            category = form.save(commit=False)

            category.created_by = request.user

            category.save()

            messages.success(request, "Category created successfully.")

            return redirect("toolbox_talk:toolbox_category_list")

    # PAGE LOAD
    else:

        form = ToolboxTalkCategoryForm()

    context = {"form": form}

    return render(request, "toolbox_talk/create_category.html", context)


def toolbox_category_list(request):
    categories = ToolboxTalkCategory.objects.all().order_by("-id")

    # SEARCH
    search = request.GET.get("search", "").strip()

    if search:
        categories = categories.filter(
            Q(category_name__icontains=search) | Q(short_code__icontains=search)
        )

    # STATUS FILTER
    status = request.GET.get("status", "")

    if status == "active":
        categories = categories.filter(is_active=True)

    elif status == "inactive":
        categories = categories.filter(is_active=False)

    # PAGINATION
    paginator = Paginator(categories, 20)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    context = {
        "categories": categories,
        "page_obj": page_obj,
        "search": search,
        "status": status,
    }

    return render(request, "toolbox_talk/category_list.html", context)


def toolbox_category_update(request, pk):
    category = get_object_or_404(ToolboxTalkCategory, pk=pk)

    # FORM SUBMIT
    if request.method == "POST":

        form = ToolboxTalkCategoryForm(request.POST, instance=category)

        # VALIDATION
        if form.is_valid():

            form.save()

            messages.success(request, "Category updated successfully.")

            return redirect("toolbox_talk:toolbox_category_list")

    # PAGE LOAD
    else:

        form = ToolboxTalkCategoryForm(instance=category)

    context = {"form": form, "category": category}

    return render(request, "toolbox_talk/update_category.html", context)


def toolbox_category_delete(request, pk):

    """
    Delete Toolbox Talk Category

    Developed by Rajan
    """

    category = get_object_or_404(ToolboxTalkCategory, pk=pk)

    # DELETE CONFIRM
    if request.method == "POST":

        category.delete()

        messages.success(request, "Category deleted successfully.")

        return redirect("toolbox_talk:toolbox_category_list")

    context = {"category": category}

    return render(request, "toolbox_talk/delete_category.html", context)
@login_required
def toolbox_topic_create(request):
    if request.method == "POST":
        form = ToolboxTalkTopicForm(request.POST)
        if form.is_valid():
            topic = form.save(commit=False)
            topic.created_by = request.user
            topic.save()
            safety_points = request.POST.getlist("safety_point")

            learning_objectives = request.POST.getlist("learning_objective")

            reference_documents = request.POST.getlist("reference_document")

            attachment_types = request.POST.getlist("attachment_type")

            attachment_urls = request.POST.getlist("attachment_url")

            attachment_files = request.FILES.getlist("attachment_file")

            file_index = 0

            for index in range(len(safety_points)):

                detail = ToolboxTalkTopicDetail()

                detail.topic = topic

                detail.safety_point = safety_points[index]

                detail.learning_objective = learning_objectives[index]

                detail.reference_document = reference_documents[index]

                detail.attachment_type = attachment_types[index]

                if attachment_types[index] == "FILE":

                    if file_index < len(attachment_files):

                        detail.attachment_file = attachment_files[file_index]

                        file_index += 1

                elif attachment_types[index] == "URL":

                    detail.attachment_url = attachment_urls[index]

                detail.display_order = index + 1

                detail.save()

            messages.success(request, "Topic created successfully.")

            return redirect("toolbox_talk:topic_list")

    else:

        form = ToolboxTalkTopicForm()

    context = {"form": form, "page_title": "Create Toolbox Talk Topic"}

    return render(request, "toolbox_talk/topic_create.html", context)


@login_required
def toolbox_topic_list(request):

    topics = (
        ToolboxTalkTopic.objects.select_related("category")
        .all()
        .order_by("-created_at")
    )

    search = request.GET.get("search", "")

    category = request.GET.get("category", "")

    status = request.GET.get("status", "")

    if search:

        topics = topics.filter(
            Q(topic_title__icontains=search) | Q(topic_code__icontains=search)
        )

    if category:

        topics = topics.filter(category_id=category)

    if status:
        if status == "active":
            topics = topics.filter(is_active=True)
        elif status == "inactive":
            topics = topics.filter(is_active=False)
    paginator = Paginator(topics, 2)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)
    categories = ToolboxTalkCategory.objects.filter(is_active=True).order_by(
        "category_name"
    )
    context = {
        "page_title": "Toolbox Talk Topics",
        "page_obj": page_obj,
        "categories": categories,
        "search": search,
        "selected_category": category,
        "selected_status": status,
    }
    return render(request, "toolbox_talk/topic_list.html", context)


@login_required
def toolbox_topic_update(request, pk):
    topic = get_object_or_404(ToolboxTalkTopic, pk=pk)

    if request.method == "POST":
        form = ToolboxTalkTopicForm(request.POST, instance=topic)

        if form.is_valid():
            topic = form.save()

            detail_ids = request.POST.getlist("detail_id")
            safety_points = request.POST.getlist("safety_point")
            learning_objectives = request.POST.getlist("learning_objective")
            reference_documents = request.POST.getlist("reference_document")
            attachment_types = request.POST.getlist("attachment_type")
            attachment_urls = request.POST.getlist("attachment_url")
            attachment_files = request.FILES.getlist("attachment_file")

            existing_details = {
                str(detail.id): detail for detail in topic.details.all()
            }

            retained_ids = []
            file_index = 0

            total_rows = max(
                len(safety_points),
                len(learning_objectives),
                len(reference_documents),
                len(attachment_types),
            )

            for index in range(total_rows):

                safety_point = (
                    safety_points[index].strip() if index < len(safety_points) else ""
                )

                learning_objective = (
                    learning_objectives[index].strip()
                    if index < len(learning_objectives)
                    else ""
                )

                reference_document = (
                    reference_documents[index].strip()
                    if index < len(reference_documents)
                    else ""
                )

                attachment_type = (
                    attachment_types[index] if index < len(attachment_types) else ""
                )

                attachment_url = (
                    attachment_urls[index].strip()
                    if index < len(attachment_urls)
                    else ""
                )

                detail_id = detail_ids[index] if index < len(detail_ids) else ""

                if not any(
                    [
                        safety_point,
                        learning_objective,
                        reference_document,
                        attachment_type,
                        attachment_url,
                        attachment_files[file_index]
                        if file_index < len(attachment_files)
                        else None,
                    ]
                ):
                    continue

                # Update existing detail or create a new one
                if detail_id and detail_id in existing_details:
                    detail = existing_details[detail_id]
                    retained_ids.append(detail.id)
                else:
                    detail = ToolboxTalkTopicDetail(topic=topic)

                detail.safety_point = safety_point
                detail.learning_objective = learning_objective
                detail.reference_document = reference_document
                detail.attachment_type = attachment_type
                detail.display_order = index + 1

                if attachment_type == "FILE":

                    # Replace only when a new file is uploaded.
                    if file_index < len(attachment_files):
                        uploaded_file = attachment_files[file_index]

                        if uploaded_file:
                            detail.attachment_file = uploaded_file

                    file_index += 1

                    detail.attachment_url = ""

                elif attachment_type == "URL":

                    detail.attachment_url = attachment_url
                    detail.attachment_file = None

                else:
                    detail.attachment_url = ""
                    detail.attachment_file = None

                detail.save()

                if detail.id not in retained_ids:
                    retained_ids.append(detail.id)

            # Delete only rows removed by the user.
            topic.details.exclude(id__in=retained_ids).delete()

            messages.success(request, "Toolbox Talk Topic updated successfully.")

            return redirect("toolbox_talk:topic_list")

    else:
        form = ToolboxTalkTopicForm(instance=topic)

    topic_details = topic.details.all().order_by("display_order")

    context = {
        "form": form,
        "topic": topic,
        "topic_details": topic_details,
        "page_title": "Update Toolbox Talk Topic",
    }

    return render(request, "toolbox_talk/topic_update.html", context)


@login_required
def toolbox_topic_view(request, pk):

    topic = get_object_or_404(
        ToolboxTalkTopic.objects.select_related("category"), pk=pk
    )

    topic_details = ToolboxTalkTopicDetail.objects.filter(topic=topic).order_by(
        "display_order"
    )
    print("topic_details", topic_details)
    context = {
        "page_title": "View Toolbox Talk Topic",
        "topic": topic,
        "topic_details": topic_details,
    }
    print("context", context)

    return render(request, "toolbox_talk/topic_view.html", context)


@login_required
def toolbox_topic_delete_confirm(request, pk):

    topic = get_object_or_404(ToolboxTalkTopic, pk=pk)

    if request.method == "POST":

        try:

            topic.delete()

            messages.success(request, "Toolbox Talk Topic deleted successfully.")

        except Exception:

            messages.error(
                request,
                "This topic is already linked with Toolbox Talk Sessions and cannot be deleted.",
            )

        return redirect("toolbox_talk:topic_list")

    context = {"topic": topic, "session_count": 0}

    return render(request, "toolbox_talk/topic_delete.html", context)


# Session planning create view


@login_required
def toolbox_session_create(request):

    if request.method == "POST":
        print(request.POST)

        form = ToolboxTalkSessionPlanForm(request.POST, user=request.user)

        selected_plant_ids = request.POST.getlist("selected_plants")

        selected_zone_ids = request.POST.getlist("selected_zones")

        selected_location_ids = request.POST.getlist("selected_locations")

        selected_sublocation_ids = request.POST.getlist("selected_sublocations")

        selected_trainer_ids = request.POST.getlist("selected_trainers")

        selected_incharge_ids = request.POST.getlist("selected_incharges")
        print("TRAINERS:", selected_trainer_ids)
        print("INCHARGES:", selected_incharge_ids)

        if not selected_plant_ids:

            messages.error(request, "Please select at least one plant.")

        elif not selected_trainer_ids:

            messages.error(request, "Please select at least one trainer.")

        elif not selected_incharge_ids:

            messages.error(request, "Please select at least one incharge.")
        # backend validation so that trainer and incharge is not the same person
        elif set(selected_trainer_ids).intersection(set(selected_incharge_ids)):

            messages.error(request, "Same user cannot be Trainer and Incharge.")
            print("FORM VALID:", form.is_valid())
            print("FORM ERRORS:", form.errors)

        elif form.is_valid():

            try:

                with transaction.atomic():

                    session = form.save(commit=False)

                    session.created_by = request.user

                    session.status = "PLANNED"

                    session.save()

                    # -------------------------
                    # M2M Relationships
                    # -------------------------

                    session.plants.set(selected_plant_ids)

                    session.zones.set(selected_zone_ids)

                    session.locations.set(selected_location_ids)

                    session.sublocations.set(selected_sublocation_ids)

                    session.trainers.set(selected_trainer_ids)

                    session.incharges.set(selected_incharge_ids)

                    # -------------------------
                    # Assignment Records
                    # -------------------------

                    for trainer_id in selected_trainer_ids:

                        ToolboxSessionAssignment.objects.create(
                            session=session,
                            user_id=trainer_id,
                            role="TRAINER",
                            assigned_by=request.user,
                        )

                    for incharge_id in selected_incharge_ids:

                        ToolboxSessionAssignment.objects.create(
                            session=session,
                            user_id=incharge_id,
                            role="INCHARGE",
                            assigned_by=request.user,
                        )

                    messages.success(request, "Session created successfully.")

                    return redirect("toolbox_talk:session_list")

            except Exception as e:
                print("ERROR OCCURRED")
                print(str(e))
                import traceback

                traceback.print_exc()
                messages.error(request, f"Error creating session: {str(e)}")

        else:

            print(form.errors)

            messages.error(request, "Please correct the form errors.")

    else:

        form = ToolboxTalkSessionPlanForm(user=request.user)

    context = {
        "form": form,
        "action": "Create",
        "title": ("Create Toolbox Talk Session"),
    }

    return render(request, "toolbox_talk/session_form.html", context)


@login_required
def get_topics_by_category(request):

    category_id = request.GET.get("category_id")

    topics = (
        ToolboxTalkTopic.objects.filter(category_id=category_id)
        .values("id", "topic_title")
        .order_by("topic_title")
    )

    return JsonResponse(list(topics), safe=False)


# get trainer /Safety Manager based on plant
@login_required
def get_trainers_by_plants(request):
    """
    AJAX:  Safety Managers for selected plants.
    Used in schedule create form checkbox section.
    """
    plant_ids = request.GET.get("plant_ids", "")
    print(plant_ids)

    if not plant_ids:
        return JsonResponse({"users": []})

    ids = [pid.strip() for pid in plant_ids.split(",") if pid.strip()]

    users = (
        User.objects.filter(
            plant__id__in=ids,
            role__name__in=["SAFETY MANAGER"],
            is_active_employee=True,
            is_active=True,
        )
        .select_related("plant", "role", "department")
        .order_by("plant__name", "first_name")
    )

    users_data = []
    for u in users:
        users_data.append(
            {
                "id": u.id,
                "full_name": u.get_full_name(),
                "role": u.role.name if u.role else "",
                "department": u.department.name if u.department else "",
                "plant_name": u.plant.name if u.plant else "",
                "plant_id": u.plant.id if u.plant else None,
            }
        )

    return JsonResponse({"users": users_data})


@login_required
def get_incharges_by_plants(request):
    """
    AJAX: Get HODs  for selected plants.
    Used in schedule create form checkbox section.
    """
    plant_ids = request.GET.get("plant_ids", "")

    if not plant_ids:
        return JsonResponse({"users": []})

    ids = [pid.strip() for pid in plant_ids.split(",") if pid.strip()]

    users = (
        User.objects.filter(
            plant__id__in=ids,
            role__name__in=["HOD"],
            is_active_employee=True,
            is_active=True,
        )
        .select_related("plant", "role", "department")
        .order_by("plant__name", "first_name")
    )
    users_data = []
    for u in users:
        users_data.append(
            {
                "id": u.id,
                "full_name": u.get_full_name(),
                "role": u.role.name if u.role else "",
                "department": u.department.name if u.department else "",
                "plant_name": u.plant.name if u.plant else "",
                "plant_id": u.plant.id if u.plant else None,
            }
        )
    return JsonResponse({"users": users_data})


# session list
@login_required
def toolbox_session_list(request):
    """List all Toolbox Talk Sessions"""
    sessions = ToolboxTalkSessionPlan.objects.select_related(
        "category", "topic", "department", "created_by"
    ).prefetch_related("plants", "trainers", "incharges")
    # User-based filtering
    if request.user.is_superuser or request.user.is_admin_user:
        pass
    elif hasattr(request.user, "get_all_plants"):
        user_plants = request.user.get_all_plants()
        sessions = sessions.filter(plants__in=user_plants).distinct()
    else:
        sessions = sessions.none()
    # Filters
    status = request.GET.get("status")
    plant_id = request.GET.get("plant")
    trainer_id = request.GET.get("trainer")
    incharge_id = request.GET.get("incharge")
    search = request.GET.get("search")
    # Status Filter
    if status:
        sessions = sessions.filter(status=status)
    # Plant Filter
    if plant_id:
        sessions = sessions.filter(plants__id=plant_id)
    # Trainer Filter
    if trainer_id:
        sessions = sessions.filter(trainers__id=trainer_id)
    # Incharge Filter
    if incharge_id:
        sessions = sessions.filter(incharges__id=incharge_id)
    # Search Filter
    if search:
        sessions = sessions.filter(
            Q(session_no__icontains=search)
            | Q(topic__topic_title__icontains=search)
            | Q(category__category_name__icontains=search)
            | Q(trainers__first_name__icontains=search)
            | Q(trainers__last_name__icontains=search)
            | Q(incharges__first_name__icontains=search)
            | Q(incharges__last_name__icontains=search)
        )
    sessions = sessions.distinct().order_by("-planned_date", "-created_at")
    # Pagination
    paginator = Paginator(sessions, 20)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)
    # Dropdown Data
    plants = Plant.objects.filter(is_active=True)
    trainers = User.objects.filter(is_active_employee=True).order_by(
        "first_name", "last_name"
    )
    incharges = User.objects.filter(is_active=True).order_by("first_name", "last_name")
    context = {
        "page_obj": page_obj,
        "status_choices": ToolboxTalkSessionPlan.STATUS_CHOICES,
        "plants": plants,
        "trainers": trainers,
        "incharges": incharges,
        "selected_status": status,
        "selected_plant": plant_id,
        "selected_trainer": trainer_id,
        "selected_incharge": incharge_id,
        "search": search,
    }
    return render(request, "toolbox_talk/session_list.html", context)

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp")
def _is_image_name(name):
    return bool(name) and name.lower().endswith(IMAGE_EXTS)

def _session_report_context(session):
    """Everything the session detail page needs, in one place."""
    # ---- topic points (+ trainer remark for each point) ----
    topic_details = (
        list(session.topic.details.all().order_by("display_order"))
        if session.topic_id
        else []
    )
    conduct = ToolboxTalkConduct.objects.filter(session=session).first()
    remark_map = (
        {d.topic_detail_id: d.trainer_remark for d in conduct.details.all()}
        if conduct
        else {}
    )
    for d in topic_details:
        d.conduct_remark = remark_map.get(d.id)
        d.attachment_is_image = bool(
            d.attachment_file and _is_image_name(d.attachment_file.name)
        )
    # ---- attendance ----
    attendance = ToolboxTalkAttendance.objects.filter(session=session).first()
    present_attendees = (
        list(
            attendance.attendees.select_related("user", "marked_by").filter(
                present=True
            )
        )
        if attendance
        else []
    )
    expected = session.expected_participants or 0
    present = len(present_attendees)
    attendance_pct = min(round(present / expected * 100, 1), 100) if expected else 0
    # ---- evidence files ----
    evidences = list(session.evidences.select_related("uploaded_by").all())
    for e in evidences:
        e.is_image = bool(e.file and _is_image_name(e.file.name))
    return {
        "topic_details": topic_details,
        "conduct": conduct,
        "attendance": attendance,
        "present_attendees": present_attendees,
        "expected_count": expected,
        "present_count": present,
        "absent_count": max(expected - present, 0),
        "attendance_pct": attendance_pct,
        "evidences": evidences,
        "session_assignments": session.assignments.select_related(
            "user", "assigned_by"
        ),
    }


# toolbox session detailed view page
@login_required
def toolbox_session_view(request, pk):
    """View complete Session Details"""
    session = get_object_or_404(
        ToolboxTalkSessionPlan.objects.select_related(
            "category", "topic", "department", "created_by"
        ).prefetch_related(
            "plants", "zones", "locations", "sublocations", "trainers", "incharges"
        ),
        pk=pk,
    )
    user = request.user
    is_admin = user.is_superuser or getattr(user, "is_admin_user", False)
    is_member = (
        session.trainers.filter(pk=user.pk).exists()
        or session.incharges.filter(pk=user.pk).exists()
    )
    if not is_admin and not is_member:
        messages.error(request, "You do not have permission to view this session!")
        return redirect("toolbox_talk:session_list")
    # this user's own assignment (None for admins who are not assigned)
    assignment = ToolboxSessionAssignment.objects.filter(
        session=session, user=user
    ).first()
    context = {
        "session": session,
        "assignment": assignment,
        "is_admin": is_admin,
        "can_edit": is_admin and session.status not in ["COMPLETED", "CANCELLED"],
    }
    context.update(_session_report_context(session))
    return render(request, "toolbox_talk/session_view.html", context)


@login_required
def session_detail(request, pk):
    """Single detail page for any assignment."""
    assignment = get_object_or_404(
        ToolboxSessionAssignment.objects.select_related(
            "session",
            "session__category",
            "session__topic",
            "session__department",
            "session__created_by",
            "user",
        ),
        pk=pk,
        user=request.user,
    )
    _annotate_assignment(assignment)
    session = assignment.session
    context = {
        "assignment": assignment,
        "session": session,
        "is_admin": False,
        "can_edit": False,
        # Display actions only after acceptance
        "show_mark_attendance": (
            assignment.role == "INCHARGE" and assignment.status == "ACCEPTED"
        ),
        "show_conduct_session": (
            assignment.role == "TRAINER" and assignment.status == "ACCEPTED"
        ),
    }
    context.update(_session_report_context(session))
    return render(request, "toolbox_talk/session_detail.html", context)


@login_required
def toolbox_session_edit(request, pk):
    """Edit Toolbox Talk Session"""
    session = get_object_or_404(ToolboxTalkSessionPlan, pk=pk)
    if request.method == "POST":
        form = ToolboxTalkSessionPlanForm(request.POST, instance=session)
        if form.is_valid():
            session = form.save(commit=False)
            session.save()
            selected_plants = request.POST.getlist("selected_plants")
            session.plants.set(Plant.objects.filter(id__in=selected_plants))
            selected_zones = request.POST.getlist("selected_zones")
            session.zones.set(Zone.objects.filter(id__in=selected_zones))
            selected_locations = request.POST.getlist("selected_locations")
            session.locations.set(Location.objects.filter(id__in=selected_locations))
            selected_sublocations = request.POST.getlist("selected_sublocations")
            session.sublocations.set(
                SubLocation.objects.filter(id__in=selected_sublocations)
            )
            selected_trainers = request.POST.getlist("selected_trainers")
            session.trainers.set(User.objects.filter(id__in=selected_trainers))
            selected_incharges = request.POST.getlist("selected_incharges")
            session.incharges.set(User.objects.filter(id__in=selected_incharges))
            messages.success(request, "Session updated successfully.")
            return redirect("toolbox_talk:session_list")
    else:
        form = ToolboxTalkSessionPlanForm(instance=session)
    context = {
        "form": form,
        "session": session,
        "title": "Edit Toolbox Talk Session",
        "action": "Update",
        "is_edit": True,
    }
    return render(request, "toolbox_talk/session_form.html", context)


@login_required
def toolbox_session_delete(request, pk):
    session = get_object_or_404(ToolboxTalkSessionPlan, pk=pk)
    if request.method == "POST":
        session.delete()
        messages.success(request, "Session deleted successfully.")
        return redirect("toolbox_talk:session_list")
    context = {"session": session}
    return render(request, "toolbox_talk/session_delete.html", context)

def _annotate_assignment(assignment):
    """
    Attach boolean action flags to an assignment so the
    template never needs role/status logic.

    Existing STATUS_CHOICES:
        PENDING, ACCEPTED, IN_PROGRESS, COMPLETED, REJECTED

    Existing ROLE_CHOICES:
        TRAINER, INCHARGE
    """
    role = assignment.role
    status = assignment.status
    # Trainer actions
    assignment.can_accept = role == "TRAINER" and status == "PENDING"
    assignment.can_start = role == "TRAINER" and status == "ACCEPTED"
    assignment.can_conduct = role == "TRAINER" and status == "IN_PROGRESS"
    # Incharge actions
    # Incharge can mark attendance as long as the session is not
    # COMPLETED or REJECTED — regardless of what the trainer has done.
    assignment.can_attendance = role == "INCHARGE" and status in (
        "PENDING",
        "ACCEPTED",
        "IN_PROGRESS",
    )
    # Both roles can always view and download
    assignment.can_download = True
    assignment.can_view = True
    # Convenience flags for the template
    assignment.is_trainer = role == "TRAINER"
    assignment.is_incharge = role == "INCHARGE"
    return assignment

def _try_complete_session(session):
    """
    Mark the session COMPLETED only when both conduct and
    attendance have been recorded.
    Called from both conduct_session and attendance_session
    so it doesn't matter which side finishes first.
    """
    conduct_done = ToolboxTalkConduct.objects.filter(session=session).exists()
    attendance_done = ToolboxTalkAttendance.objects.filter(session=session).exists()
    if conduct_done and attendance_done:
        session.status = "COMPLETED"
        session.save()
        return True
    return False

# ─────────────────────────────────────────────────────────────
# MY SESSIONS  (generic – Trainer AND Incharge)
# ─────────────────────────────────────────────────────────────


@login_required
def my_sessions(request):
    """
    Single 'My Sessions' page for the logged-in user.
    Shows all assignments regardless of role.
    """

    assignments = (
        ToolboxSessionAssignment.objects.filter(user=request.user)
        .select_related(
            "session",
            "session__topic",
            "session__category",
            "session__department",
        )
        .order_by("-created_at")
    )

    # ── Filters ──────────────────────────────────────────────
    selected_status = request.GET.get("status", "")
    selected_role = request.GET.get("role", "")

    if selected_status:
        assignments = assignments.filter(status=selected_status)

    if selected_role:
        assignments = assignments.filter(role=selected_role)

    # ── Annotate flags ───────────────────────────────────────
    for a in assignments:
        _annotate_assignment(a)

    # ── Pagination ───────────────────────────────────────────
    paginator = Paginator(assignments, 15)
    page_obj = paginator.get_page(request.GET.get("page"))

    # ── Statistics (use all assignments, not filtered) ───────
    all_assignments = ToolboxSessionAssignment.objects.filter(user=request.user)

    stats = {
        "total": all_assignments.count(),
        "assigned": all_assignments.count(),  # Total assigned
        "pending": all_assignments.filter(status="PENDING").count(),
        "accepted": all_assignments.filter(status="ACCEPTED").count(),
        "in_progress": all_assignments.filter(status="IN_PROGRESS").count(),
        "completed": all_assignments.filter(status="COMPLETED").count(),
        "rejected": all_assignments.filter(status="REJECTED").count(),
    }

    context = {
        "page_obj": page_obj,
        "stats": stats,
        "selected_status": selected_status,
        "selected_role": selected_role,
        "status_choices": ToolboxSessionAssignment.STATUS_CHOICES,
        "role_choices": ToolboxSessionAssignment.ROLE_CHOICES,
    }

    return render(request, "toolbox_talk/my_sessions.html", context)


# ─────────────────────────────────────────────────────────────
# ACCEPT SESSION
# ─────────────────────────────────────────────────────────────


@login_required
def accept_session(request, pk):
    """
    Accept a pending Toolbox Talk session assignment.
    Status: PENDING → ACCEPTED
    """

    assignment = get_object_or_404(ToolboxSessionAssignment, pk=pk, user=request.user)

    if assignment.status != "PENDING":
        messages.warning(request, "This session has already been processed.")
        return redirect("toolbox_talk:session_detail", pk=assignment.pk)

    assignment.status = "ACCEPTED"
    assignment.accepted_at = timezone.now()
    assignment.save(update_fields=["status", "accepted_at"])

    messages.success(request, "Session accepted successfully.")

    # Redirect to session detail after acceptance
    return redirect("toolbox_talk:session_detail", pk=assignment.pk)


# ─────────────────────────────────────────────────────────────
# START SESSION
# ─────────────────────────────────────────────────────────────


@login_required
def start_session(request, pk):
    """
    Trainer starts an ACCEPTED assignment.
    Status: ACCEPTED → IN_PROGRESS
    """

    assignment = get_object_or_404(
        ToolboxSessionAssignment,
        pk=pk,
        user=request.user,
        role="TRAINER",
    )

    if assignment.status != "ACCEPTED":
        messages.error(request, "Please accept the session before starting it.")
        return redirect("toolbox_talk:session_detail", pk=assignment.pk)

    assignment.status = "IN_PROGRESS"
    assignment.save()

    messages.success(request, "Session started. You can now conduct it.")
    return redirect("toolbox_talk:conduct_session", pk=assignment.pk)


# ─────────────────────────────────────────────────────────────
# CONDUCT SESSION
# ─────────────────────────────────────────────────────────────


@login_required
def conduct_session(request, pk):
    """
    Trainer fills remarks for each topic detail point.
    Editing is allowed from planned_date up to 7 days after.

    On submit:
      - Assignment status → COMPLETED
      - Session status    → COMPLETED only if attendance also exists
                           (handled by _try_complete_session)
    """

    assignment = get_object_or_404(
        ToolboxSessionAssignment,
        pk=pk,
        user=request.user,
        role="TRAINER",
    )

    session = assignment.session
    today = timezone.now().date()

    edit_end_date = session.planned_date + timedelta(days=7)
    can_edit = session.planned_date <= today <= edit_end_date
    is_before_session = today < session.planned_date
    is_expired = today > edit_end_date

    topic_details = ToolboxTalkTopicDetail.objects.filter(topic=session.topic).order_by(
        "display_order"
    )

    # Fix: Use get_or_create but handle the unique constraint properly
    try:
        conduct = ToolboxTalkConduct.objects.get(session=session)
    except ToolboxTalkConduct.DoesNotExist:
        conduct = ToolboxTalkConduct.objects.create(
            session=session,
            assignment=assignment,
        )

    if request.method == "POST":

        if not can_edit:
            messages.error(request, "The editing window for this session has expired.")
            return redirect("toolbox_talk:session_detail", pk=assignment.pk)

        # Save overall remark
        conduct.overall_remark = request.POST.get("overall_remark", "")
        conduct.save()

        # Save per-point remarks
        for detail in topic_details:
            obj, _ = ToolboxTalkConductDetail.objects.get_or_create(
                conduct=conduct,
                topic_detail=detail,
            )
            obj.trainer_remark = request.POST.get(f"remark_{detail.id}", "")
            obj.save()

        # Mark trainer assignment as COMPLETED
        assignment.status = "COMPLETED"
        assignment.completed_at = timezone.now()
        assignment.save()

        # Complete the session only if attendance is also done
        session_completed = _try_complete_session(session)

        if session_completed:
            messages.success(request, "Session conducted and fully completed.")
        else:
            messages.success(
                request,
                "Session conducted successfully. "
                "Waiting for incharge to complete attendance.",
            )

        return redirect("toolbox_talk:my_sessions")

    existing_remarks = {
        x.topic_detail_id: x.trainer_remark for x in conduct.details.all()
    }

    context = {
        "assignment": assignment,
        "session": session,
        "topic_details": topic_details,
        "conduct": conduct,
        "existing_remarks": existing_remarks,
        "can_edit": can_edit,
        "is_before_session": is_before_session,
        "is_expired": is_expired,
        "edit_end_date": edit_end_date,
    }

    return render(request, "toolbox_talk/trainer_conduct_session.html", context)


# ─────────────────────────────────────────────────────────────
# ATTENDANCE SESSION
# ─────────────────────────────────────────────────────────────


@login_required
def attendance_session(request, pk):
    """
    Incharge marks attendance and uploads evidence.

    On submit:
      - Incharge assignment status → COMPLETED
      - Session status             → COMPLETED only if conduct also exists
                                    (handled by _try_complete_session)
    """
    assignment = get_object_or_404(
        ToolboxSessionAssignment,
        pk=pk,
        user=request.user,
        role="INCHARGE",
    )
    session = assignment.session
    try:
        attendance = ToolboxTalkAttendance.objects.get(session=session)
    except ToolboxTalkAttendance.DoesNotExist:
        attendance = ToolboxTalkAttendance.objects.create(
            session=session,
            created_by=request.user,
        )

    employees = User.objects.filter(
        plant__in=session.plants.all(),
        is_active_employee=True,
    ).exclude(id__in=session.trainers.values_list("id", flat=True))
    if request.method == "POST":
        # Save overall remark
        attendance.overall_remark = request.POST.get("overall_remark", "")
        attendance.save()

        # Save evidence files
        for file in request.FILES.getlist("evidence_files"):
            ToolboxTalkEvidence.objects.create(
                session=session,
                uploaded_by=request.user,
                evidence_type="DOCUMENT",
                file=file,
            )

        # Save attendance records
        for user_id in request.POST.getlist("attendees"):
            ToolboxTalkAttendanceDetail.objects.get_or_create(
                attendance=attendance,
                user_id=user_id,
                defaults={
                    "marked_by": request.user,
                    "present": True,
                },
            )
        # Mark incharge assignment as COMPLETED
        assignment.status = "COMPLETED"
        assignment.completed_at = timezone.now()
        assignment.save()
        # Complete the session only if conduct is also done
        session_completed = _try_complete_session(session)
        if session_completed:
            messages.success(
                request, "Attendance saved. Session is now fully completed."
            )
        else:
            messages.success(
                request,
                "Attendance saved successfully. "
                "Waiting for trainer to complete conduct.",
            )
        return redirect("toolbox_talk:my_sessions")
    existing_users = list(attendance.attendees.values_list("user_id", flat=True))
    context = {
        "assignment": assignment,
        "session": session,
        "attendance": attendance,
        "employees": employees,
        "existing_users": existing_users,
    }
    return render(request, "toolbox_talk/incharge_session_attendence.html", context)

# ─────────────────────────────────────────────────────────────
# DOWNLOAD SESSION PDF
# ─────────────────────────────────────────────────────────────


@login_required
def download_session_pdf(request, pk):
    """
    Download a professional PDF report for a session.

    Authorization:
      - User must have an assignment for this session, OR
      - User must be staff / superuser
    """
    session = get_object_or_404(ToolboxTalkSessionPlan, pk=pk)
    # ── Authorization ────────────────────────────────────────
    user_has_assignment = ToolboxSessionAssignment.objects.filter(
        session=session,
        user=request.user,
    ).exists()
    if not user_has_assignment and not request.user.is_staff:
        messages.error(request, "You are not authorized to download this report.")
        return redirect("toolbox_talk:my_sessions")

    # ── Build PDF ────────────────────────────────────────────
    response = HttpResponse(content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{session.session_no}.pdf"'

    doc = SimpleDocTemplate(
        response,
        rightMargin=inch * 0.75,
        leftMargin=inch * 0.75,
        topMargin=inch * 0.75,
        bottomMargin=inch * 0.75,
    )
    styles = getSampleStyleSheet()
    story = []

    # ── Title ────────────────────────────────────────────────
    story.append(Paragraph("Toolbox Talk Session Report", styles["Title"]))
    story.append(Spacer(1, 12))

    # ── Session Info Table ───────────────────────────────────
    trainers = ", ".join(t.get_full_name() for t in session.trainers.all()) or "-"
    incharges = ", ".join(i.get_full_name() for i in session.incharges.all()) or "-"
    plants = ", ".join(p.name for p in session.plants.all()) or "-"

    info_data = [
        ["Session No", session.session_no],
        ["Category", session.category.category_name if session.category else "-"],
        ["Topic", session.topic.topic_title if session.topic else "-"],
        ["Department", str(session.department) if session.department else "-"],
        ["Planned Date", str(session.planned_date)],
        ["Planned Time", str(session.planned_time)],
        ["Plants", plants],
        ["Trainer(s)", trainers],
        ["Incharge(s)", incharges],
        ["Status", session.get_status_display()],
    ]

    info_table = Table(info_data, colWidths=[2 * inch, 4.5 * inch])
    info_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f0f0f0")),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                (
                    "ROWBACKGROUNDS",
                    (0, 0),
                    (-1, -1),
                    [colors.white, colors.HexColor("#fafafa")],
                ),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )

    story.append(info_table)
    story.append(Spacer(1, 16))

    # ── Topic Details ────────────────────────────────────────
    story.append(Paragraph("Topic Details", styles["Heading2"]))
    story.append(Spacer(1, 6))

    for detail in session.topic.details.all().order_by("display_order"):
        story.append(
            Paragraph(f"<b>Safety Point:</b> {detail.safety_point}", styles["Normal"])
        )
        story.append(
            Paragraph(
                f"<b>Learning Objective:</b> {detail.learning_objective}",
                styles["Normal"],
            )
        )
        if detail.reference_document:
            story.append(
                Paragraph(
                    f"<b>Reference:</b> {detail.reference_document}", styles["Normal"]
                )
            )
        story.append(Spacer(1, 8))

    # ── Trainer Conduct Remarks ──────────────────────────────
    # Uses related_name='conduct' (OneToOne on ToolboxTalkConduct)
    if hasattr(session, "conduct"):
        story.append(Spacer(1, 8))
        story.append(Paragraph("Trainer Remarks", styles["Heading2"]))
        story.append(Spacer(1, 4))

        conduct = session.conduct
        story.append(
            Paragraph(
                f'<b>Overall Remark:</b> {conduct.overall_remark or "-"}',
                styles["Normal"],
            )
        )

        # Uses related_name='details' on ToolboxTalkConductDetail
        for cd in conduct.details.all():
            story.append(
                Paragraph(
                    f'<b>{cd.topic_detail.safety_point}:</b> {cd.trainer_remark or "-"}',
                    styles["Normal"],
                )
            )

        story.append(Spacer(1, 8))

    # ── Attendance ───────────────────────────────────────────
    # Uses related_name='attendance' (OneToOne on ToolboxTalkAttendance)
    if hasattr(session, "attendance"):
        story.append(Paragraph("Attendance", styles["Heading2"]))
        story.append(Spacer(1, 4))

        # Uses related_name='attendees' on ToolboxTalkAttendanceDetail
        attendees = session.attendance.attendees.all()

        if attendees.exists():
            att_data = [["#", "Name", "Present"]]
            for i, att in enumerate(attendees, 1):
                att_data.append(
                    [
                        str(i),
                        att.user.get_full_name(),
                        "Yes" if att.present else "No",
                    ]
                )

            att_table = Table(att_data, colWidths=[0.5 * inch, 4 * inch, 2 * inch])
            att_table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#17a2b8")),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                        ("FONTSIZE", (0, 0), (-1, -1), 9),
                        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                        (
                            "ROWBACKGROUNDS",
                            (0, 1),
                            (-1, -1),
                            [colors.white, colors.HexColor("#f5f5f5")],
                        ),
                        ("TOPPADDING", (0, 0), (-1, -1), 4),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ]
                )
            )
            story.append(att_table)

        if session.attendance.overall_remark:
            story.append(Spacer(1, 6))
            story.append(
                Paragraph(
                    f"<b>Incharge Remark:</b> {session.attendance.overall_remark}",
                    styles["Normal"],
                )
            )

        story.append(Spacer(1, 8))

    # ── Evidence ─────────────────────────────────────────────
    # Uses related_name='evidences' on ToolboxTalkEvidence
    if session.evidences.exists():
        story.append(Paragraph("Evidence Files", styles["Heading2"]))
        story.append(Spacer(1, 4))
        for ev in session.evidences.all():
            story.append(Paragraph(f"• {ev.file.name}", styles["Normal"]))
        story.append(Spacer(1, 8))

    doc.build(story)
    return response

@login_required
def download_session_pdf(request, pk):
    """Complete Toolbox Talk session report (contractor-report format)."""

    session = get_object_or_404(
        ToolboxTalkSessionPlan.objects.select_related(
            "category", "topic", "department", "created_by", "conduct", "attendance"
        ).prefetch_related(
            "plants",
            "zones",
            "locations",
            "sublocations",
            "trainers",
            "incharges",
            "evidences",
            "topic__details",
            "conduct__details",
            "attendance__attendees__user",
        ),
        pk=pk,
    )

    user = request.user
    is_admin = (
        user.is_staff or user.is_superuser or getattr(user, "is_admin_user", False)
    )
    has_assignment = ToolboxSessionAssignment.objects.filter(
        session=session, user=user
    ).exists()

    if not (is_admin or has_assignment):
        messages.error(request, "You are not authorized to download this report.")
        return redirect("toolbox_talk:my_sessions")

    # expected but not marked present
    present_ids = []
    if hasattr(session, "attendance"):
        present_ids = [
            a.user_id for a in session.attendance.attendees.all() if a.present
        ]

    absentees = (
        User.objects.filter(plant__in=session.plants.all(), is_active_employee=True)
        .exclude(id__in=session.trainers.values_list("id", flat=True))
        .exclude(id__in=present_ids)
        .distinct()
        .order_by("first_name")
    )

    return generate_session_pdf(session, absentees=absentees)


@login_required
def toolbox_report_pdf(request):
    """Summary PDF of the sessions currently filtered on the Reports page."""

    sessions = ToolboxTalkSessionPlan.objects.select_related(
        "category", "topic", "department", "attendance"
    ).prefetch_related("plants", "trainers", "incharges", "attendance__attendees")

    # same access rule as session list
    if not (request.user.is_superuser or getattr(request.user, "is_admin_user", False)):
        if hasattr(request.user, "get_all_plants"):
            sessions = sessions.filter(plants__in=request.user.get_all_plants())
        else:
            sessions = sessions.none()

    g = request.GET
    if g.get("category"):
        sessions = sessions.filter(category_id=g["category"])
    if g.get("topic"):
        sessions = sessions.filter(topic_id=g["topic"])
    if g.get("department"):
        sessions = sessions.filter(department_id=g["department"])
    if g.get("plant"):
        sessions = sessions.filter(plants__id=g["plant"])
    if g.get("trainer"):
        sessions = sessions.filter(trainers=g["trainer"])
    if g.get("status"):
        sessions = sessions.filter(status=g["status"])
    if g.get("from_date"):
        sessions = sessions.filter(planned_date__gte=g["from_date"])
    if g.get("to_date"):
        sessions = sessions.filter(planned_date__lte=g["to_date"])

    sessions = sessions.distinct().order_by("-planned_date")

    today = timezone.localdate()
    total = sessions.count()
    completed = sessions.filter(status="COMPLETED").count()
    stats = {
        "total_sessions": total,
        "planned": sessions.filter(status="PLANNED").count(),
        "completed": completed,
        "cancelled": sessions.filter(status="CANCELLED").count(),
        "overdue": sessions.filter(status="PLANNED", planned_date__lt=today).count(),
        "completion_pct": round(completed / total * 100, 1) if total else 0,
        "total_attendance": ToolboxTalkAttendanceDetail.objects.filter(
            attendance__session__in=sessions, present=True
        ).count(),
    }

    def name_of(model, pk, attr="name"):
        obj = model.objects.filter(pk=pk).first() if pk else None
        return getattr(obj, attr, str(obj)) if obj else "All"

    filter_pairs = [
        ("Category:", name_of(ToolboxTalkCategory, g.get("category"), "category_name")),
        ("Topic:", name_of(ToolboxTalkTopic, g.get("topic"), "topic_title")),
        ("Plant:", name_of(Plant, g.get("plant"))),
        ("Department:", name_of(Department, g.get("department"))),
        (
            "Trainer:",
            (lambda u: u.get_full_name() if u else "All")(
                User.objects.filter(pk=g["trainer"]).first()
                if g.get("trainer")
                else None
            ),
        ),
        (
            "Status:",
            dict(ToolboxTalkSessionPlan.STATUS_CHOICES).get(g.get("status"), "All"),
        ),
        (
            "Period:",
            f"{g.get('from_date') or 'Start'} to {g.get('to_date') or 'Today'}",
        ),
    ]

    return generate_tbt_summary_pdf(sessions, stats, filter_pairs)