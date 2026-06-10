from django.contrib import admin
from .models import (
    Profile, Subject, Attendance, Registration,
    ExamRegistration, ExamSchedule,
    Ticket, MedicalLeave, Notification, SeatAllocation,
    AdminSettings
)


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ['user', 'role', 'branch', 'semester', 'phone']
    list_filter = ['role', 'branch']
    search_fields = ['user__username', 'user__first_name']


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    list_display = ['name', 'code', 'semester', 'branch']
    search_fields = ['name', 'code']
    list_filter = ['semester', 'branch']


@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = ['student', 'subject', 'percentage']
    list_filter = ['subject']
    search_fields = ['student__username']


@admin.register(Registration)
class RegistrationAdmin(admin.ModelAdmin):
    list_display = ['student', 'is_registered']
    list_filter = ['is_registered']


@admin.register(ExamRegistration)
class ExamRegistrationAdmin(admin.ModelAdmin):
    list_display = ['student', 'payment_method', 'total_fee', 'is_paid', 'status', 'qr_hash']
    list_filter = ['payment_method', 'is_paid', 'status']
    search_fields = ['student__username']


@admin.register(ExamSchedule)
class ExamScheduleAdmin(admin.ModelAdmin):
    list_display = ['subject', 'date', 'time', 'room']
    list_filter = ['date']


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = ['id', 'student', 'category', 'subject_desc', 'status', 'created_at']
    list_filter = ['status', 'category']
    search_fields = ['student__username', 'subject_desc']
    readonly_fields = ['created_at', 'resolved_at']


@admin.register(MedicalLeave)
class MedicalLeaveAdmin(admin.ModelAdmin):
    list_display = ['student', 'subject', 'status', 'submitted_at']
    list_filter = ['status']
    search_fields = ['student__username']
    readonly_fields = ['submitted_at']


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ['recipient', 'message', 'is_read', 'created_at']
    list_filter = ['is_read']
    search_fields = ['recipient__username']


@admin.register(SeatAllocation)
class SeatAllocationAdmin(admin.ModelAdmin):
    list_display = ['student', 'subject', 'room', 'seat_number']
    list_filter = ['room', 'subject']
    search_fields = ['student__username']


@admin.register(AdminSettings)
class AdminSettingsAdmin(admin.ModelAdmin):
    list_display = ['global_download_enabled', 'release_date']

    def has_add_permission(self, request):
        # Only allow one instance
        if self.model.objects.count() >= 1:
            return False
        return super().has_add_permission(request)

    def has_delete_permission(self, request, obj=None):
        return False