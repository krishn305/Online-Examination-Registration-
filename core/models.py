from django.db import models
from django.contrib.auth.models import User


# ================= PROFILE =================
class Profile(models.Model):
    ROLE_CHOICES = (
        ('student', 'Student'),
        ('advisor', 'Advisor'),
        ('admin', 'Admin'),
    )

    BRANCH_CHOICES = [
        ('Computer Science and Engineering', 'Computer Science and Engineering'),
        ('Information Technology', 'Information Technology'),
        ('Electrical Engineering', 'Electrical Engineering'),
        ('Mechanical Engineering', 'Mechanical Engineering'),
        ('Civil Engineering', 'Civil Engineering'),
        ('Biotechnology', 'Biotechnology'),
        ('Textile Engineering', 'Textile Engineering'),
        ('Architecture', 'Architecture'),
        ('Instrumentation and Electronics Engineering', 'Instrumentation and Electronics Engineering'),
        ('Fashion & Apparel Technology', 'Fashion & Apparel Technology'),
        ('Plan', 'Plan'),
        ('MCA', 'MCA'),
    ]
    SEMESTER_CHOICES = [(i, str(i)) for i in range(1, 11)]

    user = models.OneToOneField(User, on_delete=models.CASCADE)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES)
    branch = models.CharField(max_length=100, choices=BRANCH_CHOICES, null=True, blank=True)
    semester = models.IntegerField(choices=SEMESTER_CHOICES, null=True, blank=True)
    photo = models.ImageField(upload_to='profile_photos/', null=True, blank=True)
    phone = models.CharField(max_length=15, blank=True, null=True)
    id_proof = models.FileField(upload_to='id_proofs/', null=True, blank=True)

    def __str__(self):
        return f"{self.user.username} - {self.role}"


# ================= SUBJECT =================
class Subject(models.Model):
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=20)
    semester = models.IntegerField()
    branch = models.CharField(max_length=100)

    def __str__(self):
        return f"{self.name} ({self.code})"


# ================= ATTENDANCE =================
class Attendance(models.Model):
    student = models.ForeignKey(User, on_delete=models.CASCADE)
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    percentage = models.FloatField()
    branch = models.CharField(max_length=100, null=True, blank=True)
    semester = models.IntegerField(null=True, blank=True)

    def __str__(self):
        return f"{self.student.username} - {self.subject.name} - {self.percentage}%"


# ================= REGISTRATION =================
class Registration(models.Model):
    student = models.ForeignKey(User, on_delete=models.CASCADE)
    subjects = models.ManyToManyField(Subject, blank=True)
    is_registered = models.BooleanField(default=False)
    payment_method = models.CharField(max_length=50, null=True, blank=True)
    total_fee = models.IntegerField(default=0)

    def __str__(self):
        return f"{self.student.username}"


# ================= EXAM SCHEDULE =================
class ExamSchedule(models.Model):
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    date = models.DateField()
    time = models.CharField(max_length=50)
    room = models.CharField(max_length=50)

    def __str__(self):
        return self.subject.name


# ================= EXAM REGISTRATION =================
class ExamRegistration(models.Model):
    STATUS_CHOICES = (
        ('pending', 'Pending'),
        ('verified', 'Verified'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
    )

    student = models.ForeignKey(User, on_delete=models.CASCADE)
    subjects = models.ManyToManyField(Subject)
    total_fee = models.FloatField(default=0)
    payment_method = models.CharField(max_length=50)
    is_paid = models.BooleanField(default=False)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    qr_hash = models.CharField(max_length=64, unique=True, null=True, blank=True)

    def __str__(self):
        return f"{self.student.username} - Paid: {self.is_paid} - Status: {self.status}"


# ================= HELPDESK TICKET =================
class Ticket(models.Model):
    STATUS_CHOICES = (
        ('open', 'Open'),
        ('in_progress', 'In Progress'),
        ('resolved', 'Resolved'),
    )
    CATEGORY_CHOICES = (
        ('payment', 'Payment Issue'),
        ('attendance', 'Attendance Dispute'),
        ('registration', 'Registration Problem'),
        ('admit_card', 'Admit Card Issue'),
        ('other', 'Other'),
    )

    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='tickets')
    category = models.CharField(max_length=50, choices=CATEGORY_CHOICES, default='other')
    subject_desc = models.CharField(max_length=200)
    description = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='open')
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    advisor_note = models.TextField(blank=True, null=True)
    resolved_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='resolved_tickets'
    )

    def __str__(self):
        return f"#{self.id} [{self.status}] {self.student.username} - {self.subject_desc}"


# ================= MEDICAL LEAVE =================
class MedicalLeave(models.Model):
    STATUS_CHOICES = (
        ('pending', 'Pending'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
    )

    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='medical_leaves')
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, null=True, blank=True)
    certificate = models.FileField(upload_to='medical_certificates/')
    reason = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    submitted_at = models.DateTimeField(auto_now_add=True)
    reviewed_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='reviewed_leaves'
    )
    advisor_note = models.TextField(blank=True, null=True)

    def __str__(self):
        return f"{self.student.username} - {self.status}"


# ================= NOTIFICATION =================
class Notification(models.Model):
    recipient = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    message = models.TextField()
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    icon = models.CharField(max_length=10, default='🔔')

    def __str__(self):
        return f"→ {self.recipient.username}: {self.message[:50]}"


# ================= SEAT ALLOCATION =================
class SeatAllocation(models.Model):
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='seat_allocations')
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    room = models.CharField(max_length=50)
    seat_number = models.CharField(max_length=20)
    row = models.IntegerField(default=1)
    col = models.IntegerField(default=1)
    generated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.student.username} | {self.subject.code} | Room {self.room} Seat {self.seat_number}"


# ================= ADMIN SETTINGS (Singleton) =================
class AdminSettings(models.Model):
    global_download_enabled = models.BooleanField(default=False)
    release_date = models.DateTimeField(null=True, blank=True)
    admin_signature = models.ImageField(upload_to='admin_assets/', null=True, blank=True)
    admin_stamp = models.ImageField(upload_to='admin_assets/', null=True, blank=True)

    class Meta:
        verbose_name = "Admin Settings"
        verbose_name_plural = "Admin Settings"

    def __str__(self):
        return "Admin Settings"

    @classmethod
    def get_instance(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj