from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpResponse, JsonResponse
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.template.loader import get_template
from django.views.decorators.csrf import csrf_exempt
from django.utils import timezone
from django.conf import settings
from django.db.models import Avg, Count
import os
import json
import uuid
import razorpay
import openpyxl
import pandas as pd
import qrcode
import io
import base64

from xhtml2pdf import pisa

from .models import (
    Profile,
    Attendance,
    Registration,
    Subject,
    ExamRegistration,
    ExamSchedule,
    Ticket,
    MedicalLeave,
    Notification,
    SeatAllocation,
    AdminSettings,
)


# ─────────────────────────────────────────────
# 🔐 LOGIN
# ─────────────────────────────────────────────
def login_view(request):
    if request.method == 'POST':
        role = request.POST['role'].strip().lower()
        username = request.POST['username']
        password = request.POST['password']

        user = authenticate(request, username=username, password=password)

        if user:
            if role in ["admin", "admin / controller"]:
                if user.is_staff:
                    login(request, user)
                    return redirect('/admin-dashboard/')
                else:
                    return render(request, 'login.html', {'error': 'Not an admin user'})

            try:
                profile = Profile.objects.get(user=user)
            except Profile.DoesNotExist:
                return render(request, 'login.html', {'error': 'Profile not found'})

            if profile.role.strip().lower() != role:
                return render(request, 'login.html', {'error': 'Wrong role selected'})

            login(request, user)

            if role == "advisor":
                return redirect('/advisor-dashboard/')

            return redirect('/dashboard/')

        else:
            return render(request, 'login.html', {'error': 'Invalid login'})

    return render(request, 'login.html')


# ─────────────────────────────────────────────
# 📊 STUDENT DASHBOARD
# ─────────────────────────────────────────────
def dashboard(request):
    if not request.user.is_authenticated:
        return redirect('/')

    profile = Profile.objects.get(user=request.user)
    attendance = Attendance.objects.filter(student=request.user)

    eligible = all(att.percentage >= 75 for att in attendance) if attendance.exists() else False

    registration = ExamRegistration.objects.filter(student=request.user).first()

    labels = [att.subject.name for att in attendance]
    data = [att.percentage for att in attendance]

    # 📅 Exam Schedule (calendar data)
    schedules = ExamSchedule.objects.all()
    exam_events = []
    for s in schedules:
        exam_events.append({
            'title': s.subject.name,
            'date': str(s.date),
            'time': s.time,
            'room': s.room,
        })

    # 🔔 Notifications
    notifications = Notification.objects.filter(
        recipient=request.user, is_read=False
    ).order_by('-created_at')[:5]

    # 🎫 Tickets
    tickets = Ticket.objects.filter(student=request.user).order_by('-created_at')

    # 🏥 Medical Leaves
    medical_leaves = MedicalLeave.objects.filter(student=request.user).order_by('-submitted_at')

    # 📊 Subject list for medical leave form
    subjects = Subject.objects.filter(
        branch=profile.branch, semester=profile.semester
    ) if profile.branch else Subject.objects.all()

    # 🪑 Seat Allocation
    seat_allocs = SeatAllocation.objects.filter(student=request.user)

    # 🎟️ Admit Card Access Logic
    admin_settings = AdminSettings.get_instance()
    can_download = False
    admit_status = 'not_registered'

    if registration:
        admit_status = registration.status
        if (registration.status == 'approved'
            and admin_settings.global_download_enabled
            and (admin_settings.release_date is None or timezone.now() >= admin_settings.release_date)):
            can_download = True

    context = {
        'profile': profile,
        'attendance': attendance,
        'eligible': eligible,
        'registration': registration,
        'student_name': f"{request.user.first_name} {request.user.last_name}",
        'labels': json.dumps(labels),
        'data': json.dumps(data),
        'exam_events': json.dumps(exam_events),
        'notifications': notifications,
        'unread_count': notifications.count(),
        'tickets': tickets,
        'medical_leaves': medical_leaves,
        'subjects': subjects,
        'seat_allocs': seat_allocs,
        'can_download': can_download,
        'admit_status': admit_status,
    }

    return render(request, 'student.html', context)


# ─────────────────────────────────────────────
# 📝 REGISTER EXAM
# ─────────────────────────────────────────────
def register_exam(request):
    if not request.user.is_authenticated:
        return redirect('/')

    if request.method == 'POST':
        selected = request.POST.getlist('subjects')
        payment = request.POST.get('payment')
        branch = request.POST.get('branch')
        semester = request.POST.get('semester')

        subjects = Subject.objects.filter(id__in=selected)
        total_fee = len(subjects) * 100

        # Update student profile with branch and semester
        profile = Profile.objects.get(user=request.user)
        if branch:
            profile.branch = branch
        if semester:
            profile.semester = int(semester)
        profile.save()

        # Generate unique QR hash
        qr_hash = uuid.uuid4().hex[:16]

        reg = ExamRegistration.objects.create(
            student=request.user,
            payment_method=payment,
            total_fee=total_fee,
            is_paid=True,
            status='pending',
            qr_hash=qr_hash,
        )

        reg.subjects.set(subjects)

        # Notify advisors about new registration
        advisors = Profile.objects.filter(role='advisor')
        for adv in advisors:
            Notification.objects.create(
                recipient=adv.user,
                message=f"New exam registration from {request.user.get_full_name() or request.user.username} — documents pending verification.",
                icon='📝'
            )

        return render(request, "payment_success.html", {"fee": total_fee})

    return redirect('/dashboard/')


# ─────────────────────────────────────────────
# 📄 ADMIT CARD (with QR Code + Signature)
# ─────────────────────────────────────────────
def admit_card(request):
    if not request.user.is_authenticated:
        return redirect('/')

    reg = ExamRegistration.objects.filter(
        student=request.user,
        is_paid=True
    ).first()

    # ── Eligibility Gate ──
    admin_settings = AdminSettings.get_instance()

    if not reg:
        return HttpResponse("❌ No registration found. Please register for exams first.")

    if reg.status != 'approved':
        status_messages = {
            'pending': '⏳ Your documents are still under review. Admit card will be available after approval.',
            'verified': '✅ Your documents are verified. Waiting for admin approval to release admit cards.',
            'rejected': '❌ Your registration was rejected. Please contact your advisor.',
        }
        return HttpResponse(status_messages.get(reg.status, '❌ Admit card not available.'))

    if not admin_settings.global_download_enabled:
        return HttpResponse("⏳ Admit card downloads have not been enabled yet. Please check back later.")

    if admin_settings.release_date and timezone.now() < admin_settings.release_date:
        return HttpResponse(f"⏳ Admit cards will be available after {admin_settings.release_date.strftime('%d %b %Y, %I:%M %p')}.")

    # ── Build subject data ──
    subjects = reg.subjects.all()
    attendance = Attendance.objects.filter(student=request.user)

    # Check for approved medical leave — override blockage
    approved_medical = MedicalLeave.objects.filter(
        student=request.user, status='approved'
    ).values_list('subject_id', flat=True)

    for att in attendance:
        if att.percentage < 40 and att.subject_id not in approved_medical:
            return HttpResponse("❌ Admit Card Blocked (Back Paper / Low Attendance)")

    subject_data = []
    for sub in subjects:
        att = attendance.filter(subject=sub).first()
        schedule = ExamSchedule.objects.filter(subject=sub).first()
        status = "Allowed" if att and att.percentage >= 75 else "Not Allowed"

        # Override with medical approval
        if att and att.subject_id in approved_medical:
            status = "Allowed (Medical)"

        subject_data.append({
            "code": sub.code,
            "name": sub.name,
            "date": schedule.date if schedule else "N/A",
            "time": schedule.time if schedule else "N/A",
            "status": status
        })

    # ── Generate QR Code ──
    qr_url = f"{request.scheme}://{request.get_host()}/verify/{reg.qr_hash}/"
    qr_img = qrcode.make(qr_url, box_size=4, border=2)
    qr_buffer = io.BytesIO()
    qr_img.save(qr_buffer, format='PNG')
    qr_base64 = base64.b64encode(qr_buffer.getvalue()).decode()

    # ── Admin Signature/Stamp paths ──
    sig_path = None
    stamp_path = None
    if admin_settings.admin_signature:
        sig_path = os.path.join(settings.MEDIA_ROOT, str(admin_settings.admin_signature)).replace('\\', '/')
    if admin_settings.admin_stamp:
        stamp_path = os.path.join(settings.MEDIA_ROOT, str(admin_settings.admin_stamp)).replace('\\', '/')

    logo_path = os.path.join(settings.BASE_DIR, 'static', 'images', 'logo.png')
    logo_uri = logo_path.replace('\\', '/')

    # ── Student photo path ──
    profile = Profile.objects.get(user=request.user)
    photo_path = None
    if profile.photo:
        photo_path = os.path.join(settings.MEDIA_ROOT, str(profile.photo)).replace('\\', '/')

    template = get_template("admit_card.html")

    html = template.render({
        "subjects": subject_data,
        "user": request.user,
        "profile": profile,
        "logo_path": logo_uri,
        "qr_base64": qr_base64,
        "sig_path": sig_path,
        "stamp_path": stamp_path,
        "photo_path": photo_path,
        "qr_hash": reg.qr_hash,
    })

    def link_callback(uri, rel):
        """Convert file:/// URIs and relative paths to absolute paths for xhtml2pdf."""
        if uri.startswith('file:///'):
            path = uri.replace('file:///', '')
            return path
        sUrl = settings.STATIC_URL
        sRoot = str(settings.BASE_DIR / 'static')
        mUrl = settings.MEDIA_URL
        mRoot = settings.MEDIA_ROOT
        if uri.startswith(sUrl):
            path = os.path.join(sRoot, uri.replace(sUrl, ""))
        elif uri.startswith(mUrl):
            path = os.path.join(mRoot, uri.replace(mUrl, ""))
        else:
            return uri
        return path

    # Render PDF into a BytesIO buffer first to protect HTTP headers
    pdf_buffer = io.BytesIO()
    pisa_status = pisa.CreatePDF(html, dest=pdf_buffer, link_callback=link_callback)
    
    if pisa_status.err:
        return HttpResponse('We had some errors <pre>' + html + '</pre>')
        
    from django.http import FileResponse
    pdf_buffer.seek(0)
    response = FileResponse(pdf_buffer, as_attachment=True, filename='admit_card.pdf')
    
    return response


# ─────────────────────────────────────────────
# 💳 RAZORPAY PAYMENT
# ─────────────────────────────────────────────
def create_payment(request):
    client = razorpay.Client(
        auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET)
    )

    subject_ids = request.GET.getlist('subjects[]')
    subjects = Subject.objects.filter(id__in=subject_ids)
    total_amount = len(subjects) * 100

    payment = client.order.create({
        "amount": total_amount * 100,
        "currency": "INR",
        "payment_capture": "1"
    })

    return JsonResponse({
        "order_id": payment['id'],
        "amount": total_amount
    })


# ─────────────────────────────────────────────
# 🎫 HELPDESK — STUDENT RAISES TICKET
# ─────────────────────────────────────────────
def raise_ticket(request):
    if not request.user.is_authenticated:
        return redirect('/')

    if request.method == 'POST':
        category = request.POST.get('category', 'other')
        subject_desc = request.POST.get('subject_desc', '')
        description = request.POST.get('description', '')

        Ticket.objects.create(
            student=request.user,
            category=category,
            subject_desc=subject_desc,
            description=description,
            status='open'
        )

        # Notify all advisors
        advisors = Profile.objects.filter(role='advisor')
        for adv in advisors:
            Notification.objects.create(
                recipient=adv.user,
                message=f"New ticket from {request.user.get_full_name() or request.user.username}: {subject_desc}",
                icon='🎫'
            )

    return redirect('/dashboard/#tickets')


# ─────────────────────────────────────────────
# 🔔 MARK NOTIFICATION READ (AJAX)
# ─────────────────────────────────────────────
@csrf_exempt
def mark_notification_read(request):
    if request.method == 'POST':
        nid = request.POST.get('id')
        try:
            n = Notification.objects.get(id=nid, recipient=request.user)
            n.is_read = True
            n.save()
            return JsonResponse({'status': 'ok'})
        except Notification.DoesNotExist:
            return JsonResponse({'status': 'error'})
    return JsonResponse({'status': 'error'})


# ─────────────────────────────────────────────
# 🏥 MEDICAL LEAVE — STUDENT UPLOADS
# ─────────────────────────────────────────────
def upload_medical(request):
    if not request.user.is_authenticated:
        return redirect('/')

    if request.method == 'POST':
        subject_id = request.POST.get('subject_id')
        reason = request.POST.get('reason', '')
        certificate = request.FILES.get('certificate')

        subject = Subject.objects.filter(id=subject_id).first()

        MedicalLeave.objects.create(
            student=request.user,
            subject=subject,
            certificate=certificate,
            reason=reason,
            status='pending'
        )

        # Notify advisors
        advisors = Profile.objects.filter(role='advisor')
        for adv in advisors:
            Notification.objects.create(
                recipient=adv.user,
                message=f"Medical certificate submitted by {request.user.get_full_name() or request.user.username}",
                icon='🏥'
            )

    return redirect('/dashboard/')


# ─────────────────────────────────────────────
# 🏥 APPROVE / REJECT MEDICAL LEAVE (ADVISOR)
# ─────────────────────────────────────────────
def approve_medical(request, leave_id, action):
    if not request.user.is_authenticated:
        return redirect('/')

    leave = get_object_or_404(MedicalLeave, id=leave_id)
    note = request.GET.get('note', '')

    if action == 'approve':
        leave.status = 'approved'
    elif action == 'reject':
        leave.status = 'rejected'

    leave.reviewed_by = request.user
    leave.advisor_note = note
    leave.save()

    # Notify student
    status_label = "approved ✅" if action == 'approve' else "rejected ❌"
    Notification.objects.create(
        recipient=leave.student,
        message=f"Your medical leave application has been {status_label}.",
        icon='🏥'
    )

    return redirect('/advisor-dashboard/')


# ─────────────────────────────────────────────
# 🎫 RESOLVE TICKET (ADVISOR)
# ─────────────────────────────────────────────
def resolve_ticket(request, ticket_id):
    if not request.user.is_authenticated:
        return redirect('/')

    ticket = get_object_or_404(Ticket, id=ticket_id)

    if request.method == 'POST':
        note = request.POST.get('advisor_note', '')
        ticket.status = 'resolved'
        ticket.advisor_note = note
        ticket.resolved_by = request.user
        ticket.resolved_at = timezone.now()
        ticket.save()

        # Notify student
        Notification.objects.create(
            recipient=ticket.student,
            message=f"Your ticket #{ticket.id} has been resolved: {note[:80]}",
            icon='✅'
        )

    return redirect('/advisor-dashboard/')


# ─────────────────────────────────────────────
# 🔍 ADVISOR — VERIFY / REJECT STUDENT
# ─────────────────────────────────────────────
def verify_student(request, reg_id):
    if not request.user.is_authenticated:
        return redirect('/')

    reg = get_object_or_404(ExamRegistration, id=reg_id)
    reg.status = 'verified'
    reg.save()

    # Notify the student
    Notification.objects.create(
        recipient=reg.student,
        message="✅ Your exam registration documents have been verified by the advisor. Awaiting admin approval.",
        icon='✅'
    )

    return redirect('/advisor-dashboard/')


def reject_student(request, reg_id):
    if not request.user.is_authenticated:
        return redirect('/')

    reg = get_object_or_404(ExamRegistration, id=reg_id)
    reg.status = 'rejected'
    reg.save()

    # Notify the student
    Notification.objects.create(
        recipient=reg.student,
        message="❌ Your exam registration documents have been rejected. Please re-upload and contact your advisor.",
        icon='❌'
    )

    return redirect('/advisor-dashboard/')


# ─────────────────────────────────────────────
# 👑 ADMIN — APPROVE ALL / SINGLE / REJECT
# ─────────────────────────────────────────────
def approve_all_students(request):
    if not request.user.is_authenticated or not request.user.is_staff:
        return HttpResponse("Access Denied")

    if request.method == 'POST':
        verified = ExamRegistration.objects.filter(status='verified')
        count = verified.count()
        verified.update(status='approved')

        # Notify all affected students
        for reg in ExamRegistration.objects.filter(status='approved'):
            Notification.objects.create(
                recipient=reg.student,
                message="🎉 Your exam registration has been APPROVED! You can now download your Admit Card once downloads are enabled.",
                icon='🎉'
            )

    return redirect('/admin-dashboard/')


def approve_single_student(request, reg_id):
    if not request.user.is_authenticated or not request.user.is_staff:
        return HttpResponse("Access Denied")

    reg = get_object_or_404(ExamRegistration, id=reg_id)
    reg.status = 'approved'
    reg.save()

    Notification.objects.create(
        recipient=reg.student,
        message="🎉 Your exam registration has been APPROVED! You can download your Admit Card once downloads are enabled.",
        icon='🎉'
    )

    return redirect('/admin-dashboard/')


def admin_reject_student(request, reg_id):
    if not request.user.is_authenticated or not request.user.is_staff:
        return HttpResponse("Access Denied")

    reg = get_object_or_404(ExamRegistration, id=reg_id)
    reg.status = 'rejected'
    reg.save()

    Notification.objects.create(
        recipient=reg.student,
        message="❌ Your exam registration has been rejected by the Admin.",
        icon='❌'
    )

    return redirect('/admin-dashboard/')


# ─────────────────────────────────────────────
# 🎛️ ADMIN — TOGGLE DOWNLOAD / RELEASE DATE
# ─────────────────────────────────────────────
@csrf_exempt
def toggle_download(request):
    if not request.user.is_authenticated or not request.user.is_staff:
        return HttpResponse("Access Denied")

    if request.method == 'POST':
        admin_settings = AdminSettings.get_instance()
        admin_settings.global_download_enabled = not admin_settings.global_download_enabled
        admin_settings.save()

        # Notify all approved students
        if admin_settings.global_download_enabled:
            approved_regs = ExamRegistration.objects.filter(status='approved')
            for reg in approved_regs:
                Notification.objects.create(
                    recipient=reg.student,
                    message="📥 Admit Card downloads are now OPEN! Go to your dashboard to download.",
                    icon='📥'
                )

    return redirect('/admin-dashboard/')


@csrf_exempt
def update_release_date(request):
    if not request.user.is_authenticated or not request.user.is_staff:
        return HttpResponse("Access Denied")

    if request.method == 'POST':
        date_str = request.POST.get('release_date')
        admin_settings = AdminSettings.get_instance()
        if date_str:
            from datetime import datetime
            admin_settings.release_date = datetime.strptime(date_str, '%Y-%m-%dT%H:%M')
        else:
            admin_settings.release_date = None
        admin_settings.save()

    return redirect('/admin-dashboard/')


@csrf_exempt
def upload_admin_signature(request):
    if not request.user.is_authenticated or not request.user.is_staff:
        return HttpResponse("Access Denied")

    if request.method == 'POST':
        admin_settings = AdminSettings.get_instance()
        if 'signature' in request.FILES:
            admin_settings.admin_signature = request.FILES['signature']
        if 'stamp' in request.FILES:
            admin_settings.admin_stamp = request.FILES['stamp']
        admin_settings.save()

    return redirect('/admin-dashboard/')


# ─────────────────────────────────────────────
# 🔍 QR CODE — PUBLIC VERIFICATION PAGE
# ─────────────────────────────────────────────
def verify_qr(request, qr_hash):
    try:
        reg = ExamRegistration.objects.get(qr_hash=qr_hash)
        profile = Profile.objects.get(user=reg.student)
        subjects = reg.subjects.all()

        return render(request, 'verify_student.html', {
            'found': True,
            'student': reg.student,
            'profile': profile,
            'registration': reg,
            'subjects': subjects,
        })
    except ExamRegistration.DoesNotExist:
        return render(request, 'verify_student.html', {
            'found': False,
        })


# ─────────────────────────────────────────────
# 📅 ADMIN — EXAM SCHEDULE MANAGEMENT
# ─────────────────────────────────────────────
def manage_exam_schedule(request):
    if not request.user.is_authenticated or not request.user.is_staff:
        return HttpResponse("Access Denied")

    if request.method == 'POST':
        subject_id = request.POST.get('subject_id')
        date = request.POST.get('date')
        time = request.POST.get('time')
        room = request.POST.get('room')

        subject = get_object_or_404(Subject, id=subject_id)
        ExamSchedule.objects.create(
            subject=subject,
            date=date,
            time=time,
            room=room,
        )

    return redirect('/admin-dashboard/')


def delete_exam_schedule(request, schedule_id):
    if not request.user.is_authenticated or not request.user.is_staff:
        return HttpResponse("Access Denied")

    schedule = get_object_or_404(ExamSchedule, id=schedule_id)
    schedule.delete()
    return redirect('/admin-dashboard/')


# ─────────────────────────────────────────────
# 👨‍🏫 ADVISOR DASHBOARD
# ─────────────────────────────────────────────
def advisor_dashboard(request):
    if not request.user.is_authenticated:
        return redirect('/')

    try:
        profile = Profile.objects.get(user=request.user)
    except Profile.DoesNotExist:
        return HttpResponse("Access Denied — Profile not found")

    if profile.role != "advisor":
        return HttpResponse("Access Denied")

    # Filtering
    branch = request.GET.get("branch")
    semester = request.GET.get("semester")

    students = Profile.objects.filter(role="student")
    if branch:
        students = students.filter(branch=branch)
    if semester:
        students = students.filter(semester=semester)

    subjects = Subject.objects.all()
    attendance = Attendance.objects.all()

    eligible_count = 0
    low_count = 0
    low_attendance_data = []

    student_risk = {}  # username -> 'high' | 'medium' | 'low'

    for s in students:
        att = Attendance.objects.filter(student=s.user)

        if att.exists():
            avg = sum([a.percentage for a in att]) / att.count()
        else:
            avg = 0

        s.avg = int(avg)

        # Risk Assessment
        if avg < 60:
            risk = 'high'
            low_count += 1
        elif avg < 75:
            risk = 'medium'
            low_count += 1
        else:
            risk = 'low'
            eligible_count += 1

        s.risk = risk
        student_risk[s.user.username] = risk

        for a in att:
            if a.percentage < 75:
                low_attendance_data.append({
                    "regno": s.user.username,
                    "name": s.user.first_name,
                    "subject": a.subject.code,
                    "percentage": int(a.percentage),
                    "status": "Not Eligible",
                    "risk": risk
                })

    # Attendance map for editable table
    attendance_map = {}
    for att in attendance:
        if att.student.id not in attendance_map:
            attendance_map[att.student.id] = {}
        attendance_map[att.student.id][att.subject.id] = int(att.percentage)

    # Student chart data (for modal)
    student_chart_data = {}
    for s in students:
        att_list = Attendance.objects.filter(student=s.user)
        student_chart_data[s.user.id] = {
            'labels': [a.subject.code for a in att_list],
            'values': [a.percentage for a in att_list],
            'name': s.user.get_full_name() or s.user.username,
        }

    # Tickets
    open_tickets = Ticket.objects.filter(status__in=['open', 'in_progress']).order_by('-created_at')
    resolved_tickets = Ticket.objects.filter(status='resolved').order_by('-resolved_at')[:10]

    # Medical Leaves
    pending_leaves = MedicalLeave.objects.filter(status='pending').order_by('-submitted_at')
    reviewed_leaves = MedicalLeave.objects.exclude(status='pending').order_by('-submitted_at')[:10]

    # Pending registrations (for bulk approval)
    pending_registrations = ExamRegistration.objects.filter(is_paid=True).select_related('student')

    # 🔍 Verification — Pending registrations for advisor to verify
    pending_verifications = ExamRegistration.objects.filter(
        status='pending', is_paid=True
    ).select_related('student')

    # Add profile info to verifications
    for v in pending_verifications:
        v.student_profile = Profile.objects.filter(user=v.student).first()

    # Advisor notifications
    adv_notifications = Notification.objects.filter(
        recipient=request.user, is_read=False
    ).order_by('-created_at')[:5]

    return render(request, "advisor_dashboard.html", {
        "students": students,
        "subjects": subjects,
        "attendance_map": attendance_map,
        "eligible_count": eligible_count,
        "low_count": low_count,
        "low_attendance_data": low_attendance_data,
        "open_tickets": open_tickets,
        "resolved_tickets": resolved_tickets,
        "pending_leaves": pending_leaves,
        "reviewed_leaves": reviewed_leaves,
        "pending_registrations": pending_registrations,
        "pending_verifications": pending_verifications,
        "student_chart_data": json.dumps(student_chart_data),
        "adv_notifications": adv_notifications,
        "unread_count": adv_notifications.count(),
    })


# ─────────────────────────────────────────────
# 📊 ADMIN DASHBOARD
# ─────────────────────────────────────────────
def admin_dashboard(request):
    if not request.user.is_authenticated:
        return redirect('/')
    if not request.user.is_staff:
        return HttpResponse("Access Denied")

    total_students = Profile.objects.filter(role='student').count()
    registered = ExamRegistration.objects.filter(is_paid=True).count()
    revenue = sum(reg.total_fee for reg in ExamRegistration.objects.all())

    # Branch chart
    branches = Profile.objects.values_list('branch', flat=True).distinct()
    branch_labels = []
    branch_values = []
    for b in branches:
        if b:
            count = Profile.objects.filter(branch=b, role='student').count()
            branch_labels.append(b)
            branch_values.append(count)

    # Subject attendance heatmap
    subject_data = Attendance.objects.values('subject__name').annotate(avg=Avg('percentage'))
    heatmap_labels = [d['subject__name'] for d in subject_data]
    heatmap_values = [round(float(d['avg']), 1) for d in subject_data]

    # Registration per branch (for analytics)
    reg_branch_data = {}
    for b in branches:
        if b:
            students_in_branch = Profile.objects.filter(branch=b, role='student').values_list('user', flat=True)
            reg_count = ExamRegistration.objects.filter(
                student__in=students_in_branch, is_paid=True
            ).count()
            reg_branch_data[b] = reg_count

    # Revenue breakdown
    transactions = ExamRegistration.objects.filter(is_paid=True).select_related('student')

    # Seating Plan
    seat_allocations = SeatAllocation.objects.select_related('student', 'subject').order_by('room', 'seat_number')

    # Archive status
    is_archived = getattr(settings, 'SEMESTER_ARCHIVED', False)

    # 📅 Exam Schedules
    exam_schedules = ExamSchedule.objects.select_related('subject').order_by('date', 'time')
    all_subjects = Subject.objects.all()

    # ✅ Verification Pipeline counts
    pending_count = ExamRegistration.objects.filter(status='pending', is_paid=True).count()
    verified_count = ExamRegistration.objects.filter(status='verified').count()
    approved_count = ExamRegistration.objects.filter(status='approved').count()
    rejected_count = ExamRegistration.objects.filter(status='rejected').count()

    # Verified students list (ready for admin approval)
    verified_students = ExamRegistration.objects.filter(status='verified').select_related('student')
    for vs in verified_students:
        vs.student_profile = Profile.objects.filter(user=vs.student).first()

    # All registrations with status
    all_registrations = ExamRegistration.objects.filter(is_paid=True).select_related('student').order_by('-id')
    for ar in all_registrations:
        ar.student_profile = Profile.objects.filter(user=ar.student).first()

    # 🎛️ Admin Settings
    admin_settings = AdminSettings.get_instance()

    context = {
        "total_students": total_students,
        "registered": registered,
        "revenue": revenue,
        "branch_labels": json.dumps(branch_labels),
        "branch_values": json.dumps(branch_values),
        "heatmap_labels": json.dumps(heatmap_labels),
        "heatmap_values": json.dumps(heatmap_values),
        "reg_branch_labels": json.dumps(list(reg_branch_data.keys())),
        "reg_branch_values": json.dumps(list(reg_branch_data.values())),
        "transactions": transactions,
        "seat_allocations": seat_allocations,
        "is_archived": is_archived,
        "exam_schedules": exam_schedules,
        "all_subjects": all_subjects,
        "pending_count": pending_count,
        "verified_count": verified_count,
        "approved_count": approved_count,
        "rejected_count": rejected_count,
        "verified_students": verified_students,
        "all_registrations": all_registrations,
        "admin_settings": admin_settings,
    }

    return render(request, "admin_dashboard.html", context)


# ─────────────────────────────────────────────
# 🪑 GENERATE SEATING PLAN
# ─────────────────────────────────────────────
def generate_seating(request):
    if not request.user.is_authenticated or not request.user.is_staff:
        return HttpResponse("Access Denied")

    # Clear previous allocations
    SeatAllocation.objects.all().delete()

    rooms = ['Room 101', 'Room 102', 'Room 103', 'Room 104', 'Room 105']
    SEATS_PER_ROOM = 30
    COLS = 5

    registered = ExamRegistration.objects.filter(is_paid=True).select_related('student')

    # Group by subject
    subject_students = {}
    for reg in registered:
        for sub in reg.subjects.all():
            if sub.id not in subject_students:
                subject_students[sub.id] = {'subject': sub, 'students': []}
            subject_students[sub.id]['students'].append(reg.student)

    for sub_id, info in subject_students.items():
        sub = info['subject']
        students = info['students']

        # Sort students by branch to enable anti-cheat mixing
        def get_branch(u):
            p = Profile.objects.filter(user=u).first()
            return p.branch if p else 'Unknown'

        students_with_branch = [(u, get_branch(u)) for u in students]

        # Interleave branches so same branch isn't adjacent
        from itertools import cycle
        branch_groups = {}
        for u, b in students_with_branch:
            branch_groups.setdefault(b, []).append(u)

        interleaved = []
        iters = [iter(v) for v in branch_groups.values()]
        cyc = cycle(iters)
        while iters:
            try:
                it = next(cyc)
                interleaved.append(next(it))
            except StopIteration:
                iters.remove(it)
                cyc = cycle(iters)
                if not iters:
                    break

        seat_no = 1
        room_idx = 0

        for student in interleaved:
            if seat_no > SEATS_PER_ROOM:
                seat_no = 1
                room_idx = min(room_idx + 1, len(rooms) - 1)

            row = ((seat_no - 1) // COLS) + 1
            col = ((seat_no - 1) % COLS) + 1

            SeatAllocation.objects.create(
                student=student,
                subject=sub,
                room=rooms[room_idx],
                seat_number=f"{seat_no:02d}",
                row=row,
                col=col
            )
            seat_no += 1

    return redirect('/admin-dashboard/#seating')


# ─────────────────────────────────────────────
# 💰 EXPORT REVENUE PDF
# ─────────────────────────────────────────────
def export_revenue_pdf(request):
    if not request.user.is_authenticated or not request.user.is_staff:
        return HttpResponse("Access Denied")

    transactions = ExamRegistration.objects.filter(is_paid=True).select_related('student')
    total = sum(t.total_fee for t in transactions)

    template = get_template("revenue_report.html")
    html = template.render({
        "transactions": transactions,
        "total": total,
        "generated_at": timezone.now().strftime("%d %b %Y, %I:%M %p"),
    })

    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = 'attachment; filename="revenue_report.pdf"'
    pisa.CreatePDF(html, dest=response)
    return response


# ─────────────────────────────────────────────
# 📦 ARCHIVE SEMESTER
# ─────────────────────────────────────────────
def archive_semester(request):
    if not request.user.is_authenticated or not request.user.is_staff:
        return HttpResponse("Access Denied")

    if request.method == 'POST':
        import zipfile
        import shutil

        archive_name = f"archive_semester_{timezone.now().strftime('%Y%m%d_%H%M%S')}"
        archive_dir = os.path.join(settings.BASE_DIR, 'archives', archive_name)
        os.makedirs(archive_dir, exist_ok=True)

        # Export all registrations to Excel
        regs = ExamRegistration.objects.filter(is_paid=True).select_related('student')
        data = []
        for r in regs:
            data.append({
                'Student': r.student.get_full_name() or r.student.username,
                'Reg No': r.student.username,
                'Payment Method': r.payment_method,
                'Total Fee': r.total_fee,
                'Subjects': ", ".join([s.name for s in r.subjects.all()])
            })

        df = pd.DataFrame(data)
        excel_path = os.path.join(archive_dir, 'registrations.xlsx')
        df.to_excel(excel_path, index=False)

        # Export attendance to Excel
        att_data = []
        for a in Attendance.objects.select_related('student', 'subject').all():
            att_data.append({
                'Student': a.student.get_full_name() or a.student.username,
                'Reg No': a.student.username,
                'Subject': a.subject.name,
                'Percentage': a.percentage,
            })

        df_att = pd.DataFrame(att_data)
        att_path = os.path.join(archive_dir, 'attendance.xlsx')
        df_att.to_excel(att_path, index=False)

        # Zip the archive
        zip_path = os.path.join(settings.BASE_DIR, 'archives', f"{archive_name}.zip")
        with zipfile.ZipFile(zip_path, 'w') as zf:
            for fname in os.listdir(archive_dir):
                zf.write(os.path.join(archive_dir, fname), fname)
        shutil.rmtree(archive_dir)

        # Serve the zip file
        with open(zip_path, 'rb') as f:
            response = HttpResponse(f.read(), content_type='application/zip')
            response['Content-Disposition'] = f'attachment; filename="{archive_name}.zip"'
            return response

    return redirect('/admin-dashboard/')


# ─────────────────────────────────────────────
# 📲 SEND ALL WARNINGS (WhatsApp bulk)
# ─────────────────────────────────────────────
def send_all_warnings(request):
    if not request.user.is_authenticated:
        return redirect('/')

    low_attendance = Attendance.objects.filter(percentage__lt=75).select_related('student', 'subject')

    sent = 0
    for att in low_attendance:
        profile = Profile.objects.filter(user=att.student).first()
        if profile and profile.phone:
            msg = (
                f"⚠️ LOW ATTENDANCE ALERT\n"
                f"Reg No: {att.student.username}\n"
                f"Subject: {att.subject.name}\n"
                f"Attendance: {int(att.percentage)}%\n"
                f"Please improve immediately."
            )
            try:
                send_whatsapp(profile.phone, msg)
                sent += 1
            except Exception:
                pass

        # Also create in-app notification
        Notification.objects.create(
            recipient=att.student,
            message=f"⚠️ Your attendance in {att.subject.name} is {int(att.percentage)}%. Please improve.",
            icon='⚠️'
        )

    return redirect('/advisor-dashboard/')


# ─────────────────────────────────────────────
# 📊 STUDENT ATTENDANCE DATA (AJAX — for modal)
# ─────────────────────────────────────────────
def student_attendance_data(request, user_id):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Unauthorized'}, status=401)

    att = Attendance.objects.filter(student_id=user_id).select_related('subject')
    data = {
        'labels': [a.subject.code for a in att],
        'values': [a.percentage for a in att],
    }
    return JsonResponse(data)


# ─────────────────────────────────────────────
# 👨‍🎓 STUDENT MANAGEMENT
# ─────────────────────────────────────────────
def add_student(request):
    if request.method == "POST":
        username = request.POST['username']
        name = request.POST['name']
        branch = request.POST['branch']
        semester = request.POST['semester']

        user, created = User.objects.get_or_create(username=username)
        if created:
            user.set_password(username)

        full_name = name.split()
        user.first_name = full_name[0]
        user.last_name = " ".join(full_name[1:]) if len(full_name) > 1 else ""
        user.save()

        Profile.objects.update_or_create(
            user=user,
            defaults={"role": "student", "branch": branch, "semester": semester}
        )

        return redirect('/advisor-dashboard/')


def delete_student(request, user_id):
    try:
        user = User.objects.get(id=user_id)
        user.delete()
    except Exception:
        pass
    return redirect('/advisor-dashboard/')


# ─────────────────────────────────────────────
# 📊 ATTENDANCE MANAGEMENT
# ─────────────────────────────────────────────
@csrf_exempt
def update_attendance(request):
    if request.method == "POST":
        student_id = request.POST.get("student_id")
        subject_id = request.POST.get("subject_id")
        value = request.POST.get("value")

        if value in ["", None]:
            return JsonResponse({"status": "error"})

        student = User.objects.get(id=student_id)
        subject = Subject.objects.get(id=subject_id)

        obj, created = Attendance.objects.get_or_create(
            student=student,
            subject=subject
        )
        obj.percentage = float(value)
        obj.save()

        # Risk check — auto-notify if low
        if float(value) < 75:
            Notification.objects.create(
                recipient=student,
                message=f"⚠️ Your attendance in {subject.name} has dropped to {int(float(value))}%.",
                icon='⚠️'
            )

        return JsonResponse({"status": "success"})


def upload_excel(request):
    print("🚀 UPLOAD STARTED")

    if request.method == 'POST':
        file = request.FILES['file']
        wb = openpyxl.load_workbook(file)
        sheet = wb.active
        header_row_index = None

        for i, row in enumerate(sheet.iter_rows(values_only=True)):
            if row and any("reg" in str(cell).lower() for cell in row if cell):
                header_row_index = i
                break

        if header_row_index is None:
            return redirect('/advisor-dashboard/')

        data_row_index = None
        for i, row in enumerate(sheet.iter_rows(values_only=True)):
            if row:
                numeric_count = sum(1 for cell in row if isinstance(cell, (int, float)))
                if numeric_count > 5:
                    data_row_index = i
                    break

        subject_row = None
        if data_row_index:
            for i in range(data_row_index - 1, 0, -1):
                row = list(sheet.iter_rows(min_row=i+1, max_row=i+1, values_only=True))[0]
                if row and any(cell and "CS" in str(cell) for cell in row if cell):
                    subject_row = row
                    break

        if subject_row is None:
            return redirect('/advisor-dashboard/')

        subject_map = {}
        for col_index, value in enumerate(subject_row):
            if value:
                code = str(value).strip()
                try:
                    subject = Subject.objects.get(code=code)
                    subject_map[col_index] = subject
                except Exception:
                    continue

        for row in sheet.iter_rows(min_row=header_row_index+2, values_only=True):
            if not row or not row[1]:
                continue
            reg_no = str(row[1]).strip()
            if not reg_no.isdigit():
                continue

            student, created = User.objects.get_or_create(
                username=reg_no,
                defaults={"first_name": "Student"}
            )

            for col_index, subject in subject_map.items():
                if col_index >= len(row):
                    continue
                value = row[col_index]
                if value in [None, "", "-", " "]:
                    continue
                try:
                    value = float(value)
                except Exception:
                    continue

                Attendance.objects.update_or_create(
                    student=student,
                    subject=subject,
                    defaults={'percentage': value}
                )

    return redirect('/advisor-dashboard/')


def download_sample(request):
    students = Profile.objects.filter(role="student")
    subjects = Subject.objects.all()
    data = []

    for s in students:
        row = {"RegNo": s.user.username, "Name": s.user.first_name}
        for sub in subjects:
            row[sub.code] = ""
        data.append(row)

    df = pd.DataFrame(data)
    response = HttpResponse(content_type='application/vnd.ms-excel')
    response['Content-Disposition'] = 'attachment; filename="attendance_format.xlsx"'
    df.to_excel(response, index=False)
    return response


# ─────────────────────────────────────────────
# 📲 WHATSAPP
# ─────────────────────────────────────────────
def send_whatsapp(phone, message):
    import os
    account_sid = os.environ.get('TWILIO_ACCOUNT_SID', '')
    auth_token = os.environ.get('TWILIO_AUTH_TOKEN', '')
    if not account_sid or not auth_token:
        print("[WhatsApp] Twilio not configured — skipping message.")
        return
    try:
        from twilio.rest import Client
        client = Client(account_sid, auth_token)
        client.messages.create(
            body=message,
            from_='whatsapp:+14155238886',
            to=f'whatsapp:+91{phone}'
        )
    except Exception as e:
        print(f"[WhatsApp] Failed to send: {e}")


def send_warning(request, regno, subject):
    message = (
        f"⚠️ LOW ATTENDANCE ALERT\n"
        f"Reg No: {regno}\n"
        f"Subject: {subject}\n"
        f"Your attendance is below 75%. Please improve immediately."
    )
    send_whatsapp("9348943800", message)
    return redirect('/advisor-dashboard/')


# ─────────────────────────────────────────────
# 🚪 LOGOUT
# ─────────────────────────────────────────────
def logout_view(request):
    logout(request)
    return redirect('/')