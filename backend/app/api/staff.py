import logging
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_db, require_roles
from app.core.security import get_password_hash
from app.models.staff import Attendance, Shift, ShiftAssignment
from app.models.user import User, UserRole
from app.schemas.staff import (
    AttendanceActionRequest,
    AttendanceRead,
    ShiftCreate,
    ShiftEmployeeSummary,
    ShiftRead,
    ShiftUpdate,
    StaffCreate,
    StaffRead,
    StaffUpdate,
)

logger = logging.getLogger(__name__)

STAFF_ADMIN_ROLES = [UserRole.owner, UserRole.manager]

staff_router = APIRouter(prefix="/staff", tags=["Staff Management"])
attendance_router = APIRouter(prefix="/attendance", tags=["Staff Attendance"])
shifts_router = APIRouter(prefix="/shifts", tags=["Shift Management"])


def _format_emp_id(user: User) -> str:
    return user.employee_code or f"EMP-{user.id:04d}"


def _to_staff_read(user: User, shift_id: Optional[int] = None) -> StaffRead:
    return StaffRead(
        id=user.id,
        restaurant_id=user.restaurant_id,
        employee_id=_format_emp_id(user),
        full_name=user.full_name,
        email=user.email,
        phone=user.phone,
        role=user.role,
        is_active=user.is_active,
        join_date=user.join_date or (user.created_at.date() if user.created_at else None),
        last_login=user.last_login,
        shift_id=shift_id,
        created_at=user.created_at,
        updated_at=user.updated_at,
    )


def _to_attendance_read(att: Attendance, user: User) -> AttendanceRead:
    return AttendanceRead(
        id=att.id,
        restaurant_id=att.restaurant_id,
        user_id=att.user_id,
        employee_id=_format_emp_id(user),
        employee_name=user.full_name,
        role=user.role,
        check_in=att.check_in,
        check_out=att.check_out,
        working_hours=att.working_hours,
        created_at=att.created_at,
    )


def _to_shift_read(shift: Shift) -> ShiftRead:
    assigned = [
        ShiftEmployeeSummary(
            id=a.user.id,
            employee_id=_format_emp_id(a.user),
            full_name=a.user.full_name,
            role=a.user.role,
        )
        for a in shift.assignments
        if a.user is not None
    ]
    return ShiftRead(
        id=shift.id,
        restaurant_id=shift.restaurant_id,
        name=shift.name,
        start_time=shift.start_time,
        end_time=shift.end_time,
        is_active=shift.is_active,
        assigned_employees=assigned,
        created_at=shift.created_at,
        updated_at=shift.updated_at,
    )


def _get_tenant_staff(db: Session, restaurant_id: int, user_id: int) -> User:
    user = (
        db.query(User)
        .filter(User.id == user_id, User.restaurant_id == restaurant_id)
        .first()
    )
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
    return user


def _get_user_shift_id(db: Session, restaurant_id: int, user_id: int) -> Optional[int]:
    assignment = (
        db.query(ShiftAssignment)
        .join(Shift, Shift.id == ShiftAssignment.shift_id)
        .filter(
            ShiftAssignment.restaurant_id == restaurant_id,
            ShiftAssignment.user_id == user_id,
            Shift.is_active.is_(True),
        )
        .first()
    )
    return assignment.shift_id if assignment else None


def _assign_optional_shift(db: Session, restaurant_id: int, user_id: int, shift_id: Optional[int]) -> None:
    if shift_id is None:
        return
    shift = (
        db.query(Shift)
        .filter(
            Shift.id == shift_id,
            Shift.restaurant_id == restaurant_id,
            Shift.is_active.is_(True),
        )
        .first()
    )
    if not shift:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Selected shift does not exist in this restaurant",
        )
    db.query(ShiftAssignment).filter(
        ShiftAssignment.restaurant_id == restaurant_id,
        ShiftAssignment.user_id == user_id,
    ).delete(synchronize_session=False)
    db.add(ShiftAssignment(restaurant_id=restaurant_id, shift_id=shift.id, user_id=user_id))


# ---------------- STAFF CRUD ----------------

@staff_router.get("", response_model=List[StaffRead])
def list_staff(
    include_inactive: bool = Query(True),
    role: Optional[UserRole] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*STAFF_ADMIN_ROLES)),
) -> List[StaffRead]:
    """Lists employees for the authenticated owner/manager's restaurant."""
    query = db.query(User).filter(User.restaurant_id == current_user.restaurant_id)
    if not include_inactive:
        query = query.filter(User.is_active.is_(True))
    if role is not None:
        query = query.filter(User.role == role)
    users = query.order_by(User.id.asc()).all()

    assignments = (
        db.query(ShiftAssignment)
        .join(Shift, Shift.id == ShiftAssignment.shift_id)
        .filter(ShiftAssignment.restaurant_id == current_user.restaurant_id, Shift.is_active.is_(True))
        .all()
    )
    shift_map = {a.user_id: a.shift_id for a in assignments}
    return [_to_staff_read(u, shift_map.get(u.id)) for u in users]


@staff_router.post("", response_model=StaffRead, status_code=status.HTTP_201_CREATED)
def create_staff(
    payload: StaffCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*STAFF_ADMIN_ROLES)),
) -> StaffRead:
    """Creates a new staff employee within the authenticated user's restaurant."""
    existing_email = (
        db.query(User)
        .filter(User.restaurant_id == current_user.restaurant_id, User.email == payload.email)
        .first()
    )
    if existing_email:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already exists in this restaurant")

    existing_phone = (
        db.query(User)
        .filter(User.restaurant_id == current_user.restaurant_id, User.phone == payload.phone)
        .first()
    )
    if existing_phone:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Phone number already exists in this restaurant")

    user = User(
        restaurant_id=current_user.restaurant_id,
        full_name=payload.full_name,
        email=payload.email.lower(),
        phone=payload.phone,
        role=payload.role,
        hashed_password=get_password_hash(payload.password),
        employee_code=payload.employee_code.strip() if payload.employee_code else None,
        join_date=payload.join_date or datetime.now(timezone.utc).date(),
        is_active=payload.is_active,
    )
    db.add(user)
    db.flush()
    _assign_optional_shift(db, current_user.restaurant_id, user.id, payload.shift_id)
    db.commit()
    db.refresh(user)
    logger.info("Created staff user id=%s role=%s (restaurant_id=%s)", user.id, user.role.value, user.restaurant_id)
    return _to_staff_read(user, payload.shift_id)


@staff_router.get("/{staff_id}", response_model=StaffRead)
def get_staff(
    staff_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*STAFF_ADMIN_ROLES)),
) -> StaffRead:
    """Retrieves a single employee by ID."""
    user = _get_tenant_staff(db, current_user.restaurant_id, staff_id)
    return _to_staff_read(user, _get_user_shift_id(db, current_user.restaurant_id, user.id))


@staff_router.put("/{staff_id}", response_model=StaffRead)
def update_staff(
    staff_id: int,
    payload: StaffUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*STAFF_ADMIN_ROLES)),
) -> StaffRead:
    """Updates an employee's details, role, status, or password."""
    user = _get_tenant_staff(db, current_user.restaurant_id, staff_id)
    data = payload.model_dump(exclude_unset=True)
    shift_id_provided = "shift_id" in data
    shift_id_val = data.pop("shift_id", None)

    if "email" in data and data["email"] != user.email:
        dup = (
            db.query(User)
            .filter(User.restaurant_id == current_user.restaurant_id, User.email == data["email"])
            .first()
        )
        if dup:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already exists in this restaurant")

    if "phone" in data and data["phone"] != user.phone:
        dup_phone = (
            db.query(User)
            .filter(User.restaurant_id == current_user.restaurant_id, User.phone == data["phone"])
            .first()
        )
        if dup_phone:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Phone number already exists in this restaurant")

    if "password" in data:
        pwd = data.pop("password")
        if pwd:
            user.hashed_password = get_password_hash(pwd)

    for key, val in data.items():
        setattr(user, key, val)

    if shift_id_provided:
        if shift_id_val is None:
            db.query(ShiftAssignment).filter(
                ShiftAssignment.restaurant_id == current_user.restaurant_id,
                ShiftAssignment.user_id == user.id,
            ).delete(synchronize_session=False)
        else:
            _assign_optional_shift(db, current_user.restaurant_id, user.id, shift_id_val)

    db.commit()
    db.refresh(user)
    return _to_staff_read(user, _get_user_shift_id(db, current_user.restaurant_id, user.id))


@staff_router.delete("/{staff_id}", status_code=status.HTTP_200_OK)
def delete_staff(
    staff_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*STAFF_ADMIN_ROLES)),
) -> dict:
    """Deactivates (soft-deletes) an employee account."""
    if staff_id == current_user.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot deactivate your own account")

    user = _get_tenant_staff(db, current_user.restaurant_id, staff_id)
    user.is_active = False
    db.commit()
    return {"message": "Employee deactivated successfully", "id": staff_id}


# ---------------- ATTENDANCE ----------------

@attendance_router.post("/check-in", response_model=AttendanceRead, status_code=status.HTTP_201_CREATED)
def check_in_staff(
    payload: Optional[AttendanceActionRequest] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*STAFF_ADMIN_ROLES)),
) -> AttendanceRead:
    """Records a check-in timestamp for an employee (defaults to current user)."""
    target_user_id = payload.user_id if payload and payload.user_id is not None else current_user.id
    user = _get_tenant_staff(db, current_user.restaurant_id, target_user_id)

    open_entry = (
        db.query(Attendance)
        .filter(
            Attendance.restaurant_id == current_user.restaurant_id,
            Attendance.user_id == user.id,
            Attendance.check_out.is_(None),
        )
        .first()
    )
    if open_entry:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Employee is already checked in")

    record = Attendance(
        restaurant_id=current_user.restaurant_id,
        user_id=user.id,
        check_in=datetime.now(timezone.utc),
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return _to_attendance_read(record, user)


@attendance_router.post("/check-out", response_model=AttendanceRead)
def check_out_staff(
    payload: Optional[AttendanceActionRequest] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*STAFF_ADMIN_ROLES)),
) -> AttendanceRead:
    """Records check-out and calculates working hours for an active attendance log."""
    target_user_id = payload.user_id if payload and payload.user_id is not None else current_user.id
    user = _get_tenant_staff(db, current_user.restaurant_id, target_user_id)

    open_entry = (
        db.query(Attendance)
        .filter(
            Attendance.restaurant_id == current_user.restaurant_id,
            Attendance.user_id == user.id,
            Attendance.check_out.is_(None),
        )
        .order_by(Attendance.id.desc())
        .first()
    )
    if not open_entry:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No active check-in found for employee")

    now = datetime.now(timezone.utc)
    check_in_utc = open_entry.check_in if open_entry.check_in.tzinfo else open_entry.check_in.replace(tzinfo=timezone.utc)
    hours = Decimal(str(max(0.0, (now - check_in_utc).total_seconds() / 3600.0))).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )

    open_entry.check_out = now
    open_entry.working_hours = hours
    db.commit()
    db.refresh(open_entry)
    return _to_attendance_read(open_entry, user)


@attendance_router.get("", response_model=List[AttendanceRead])
def list_attendance(
    user_id: Optional[int] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*STAFF_ADMIN_ROLES)),
) -> List[AttendanceRead]:
    """Lists attendance logs for the restaurant with optional employee/date filters."""
    query = (
        db.query(Attendance)
        .options(joinedload(Attendance.user))
        .filter(Attendance.restaurant_id == current_user.restaurant_id)
    )
    if user_id is not None:
        query = query.filter(Attendance.user_id == user_id)
    if start_date is not None:
        query = query.filter(Attendance.check_in >= datetime.combine(start_date, datetime.min.time(), tzinfo=timezone.utc))
    if end_date is not None:
        query = query.filter(
            Attendance.check_in < datetime.combine(end_date + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)
        )

    rows = query.order_by(Attendance.check_in.desc(), Attendance.id.desc()).all()
    return [_to_attendance_read(r, r.user) for r in rows if r.user is not None]


# ---------------- SHIFTS ----------------

def _sync_shift_assignments(
    db: Session,
    restaurant_id: int,
    shift: Shift,
    employee_ids: List[int],
) -> None:
    unique_ids = list(dict.fromkeys(employee_ids))
    if unique_ids:
        valid_users = (
            db.query(User)
            .filter(User.restaurant_id == restaurant_id, User.id.in_(unique_ids))
            .all()
        )
        if len(valid_users) != len(unique_ids):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="One or more employees do not belong to this restaurant")

    db.query(ShiftAssignment).filter(ShiftAssignment.shift_id == shift.id).delete(synchronize_session=False)
    for uid in unique_ids:
        db.add(ShiftAssignment(restaurant_id=restaurant_id, shift_id=shift.id, user_id=uid))


@shifts_router.get("", response_model=List[ShiftRead])
def list_shifts(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*STAFF_ADMIN_ROLES)),
) -> List[ShiftRead]:
    """Lists work shifts and assigned employees for the restaurant."""
    shifts = (
        db.query(Shift)
        .options(joinedload(Shift.assignments).joinedload(ShiftAssignment.user))
        .filter(Shift.restaurant_id == current_user.restaurant_id, Shift.is_active.is_(True))
        .order_by(Shift.start_time.asc(), Shift.id.asc())
        .all()
    )
    return [_to_shift_read(s) for s in shifts]


@shifts_router.post("", response_model=ShiftRead, status_code=status.HTTP_201_CREATED)
def create_shift(
    payload: ShiftCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*STAFF_ADMIN_ROLES)),
) -> ShiftRead:
    """Creates a work shift and assigns employees."""
    shift = Shift(
        restaurant_id=current_user.restaurant_id,
        name=payload.name.strip(),
        start_time=payload.start_time,
        end_time=payload.end_time,
        is_active=payload.is_active,
    )
    db.add(shift)
    db.flush()
    _sync_shift_assignments(db, current_user.restaurant_id, shift, payload.assigned_employee_ids)
    db.commit()

    loaded = (
        db.query(Shift)
        .options(joinedload(Shift.assignments).joinedload(ShiftAssignment.user))
        .filter(Shift.id == shift.id)
        .first()
    )
    return _to_shift_read(loaded)


@shifts_router.put("/{shift_id}", response_model=ShiftRead)
def update_shift(
    shift_id: int,
    payload: ShiftUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*STAFF_ADMIN_ROLES)),
) -> ShiftRead:
    """Updates a shift's schedule or assigned employees."""
    shift = (
        db.query(Shift)
        .filter(Shift.id == shift_id, Shift.restaurant_id == current_user.restaurant_id)
        .first()
    )
    if not shift:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shift not found")

    data = payload.model_dump(exclude_unset=True)
    assigned_ids = data.pop("assigned_employee_ids", None)
    for key, val in data.items():
        setattr(shift, key, val)

    if assigned_ids is not None:
        _sync_shift_assignments(db, current_user.restaurant_id, shift, assigned_ids)

    db.commit()
    loaded = (
        db.query(Shift)
        .options(joinedload(Shift.assignments).joinedload(ShiftAssignment.user))
        .filter(Shift.id == shift.id)
        .first()
    )
    return _to_shift_read(loaded)


@shifts_router.delete("/{shift_id}", status_code=status.HTTP_200_OK)
def delete_shift(
    shift_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*STAFF_ADMIN_ROLES)),
) -> dict:
    """Soft-deletes a shift."""
    shift = (
        db.query(Shift)
        .filter(Shift.id == shift_id, Shift.restaurant_id == current_user.restaurant_id)
        .first()
    )
    if not shift:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shift not found")

    shift.is_active = False
    db.commit()
    return {"message": "Shift deleted successfully", "id": shift_id}
