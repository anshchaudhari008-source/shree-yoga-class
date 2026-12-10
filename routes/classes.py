"""Admin class management routes."""

from __future__ import annotations

import re

from flask import Blueprint, flash, redirect, render_template, request, url_for

from models import YogaClass, db
from services.activity_service import log_activity
from services.auth_service import admin_required
from services.storage_service import StorageValidationError, validate_and_save_thumbnail

classes_bp = Blueprint("classes", __name__, url_prefix="/admin/classes")


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "yoga-class"
    candidate = base
    counter = 2
    while YogaClass.query.filter_by(slug=candidate).first() is not None:
        candidate = f"{base}-{counter}"
        counter += 1
    return candidate


@classes_bp.route("/")
@admin_required
def list_classes():
    classes = YogaClass.query.order_by(YogaClass.sort_order.asc(), YogaClass.id.asc()).all()
    return render_template("admin/classes.html", classes=classes)


@classes_bp.route("/new", methods=["GET", "POST"])
@admin_required
def create_class():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        status = request.form.get("status", "active").strip().lower()
        if status not in {"active", "inactive"}:
            status = "active"

        if not name:
            flash("Class name is required.", "error")
            return render_template("admin/class_form.html", yoga_class=None), 400

        if YogaClass.query.filter(db.func.lower(YogaClass.name) == name.lower()).first():
            flash("A class with that name already exists.", "error")
            return render_template("admin/class_form.html", yoga_class=None), 400

        thumb_path = "assets/images/yoga-class.webp"
        thumb_file = request.files.get("thumbnail")
        if thumb_file and thumb_file.filename:
            try:
                saved = validate_and_save_thumbnail(thumb_file)
                if saved:
                    thumb_path = saved
            except StorageValidationError as exc:
                flash(str(exc), "error")
                return render_template("admin/class_form.html", yoga_class=None), 400

        max_order = db.session.query(db.func.max(YogaClass.sort_order)).scalar() or 6
        yc = YogaClass(
            name=name,
            slug=_slugify(name),
            description=description,
            thumbnail_path=thumb_path,
            status=status,
            sort_order=int(max_order) + 1,
            is_default=False,
        )
        db.session.add(yc)
        db.session.flush()
        log_activity("CLASS_CREATED", f"Created class '{yc.name}'", class_id=yc.id)
        db.session.commit()
        flash(f"Class '{yc.name}' created successfully.", "success")
        return redirect(url_for("classes.list_classes"))

    return render_template("admin/class_form.html", yoga_class=None)


@classes_bp.route("/<int:class_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_class(class_id: int):
    yc = db.session.get(YogaClass, class_id)
    if yc is None:
        flash("Class not found.", "error")
        return redirect(url_for("classes.list_classes"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        status = request.form.get("status", "active").strip().lower()
        if status not in {"active", "inactive"}:
            status = "active"

        if not name:
            flash("Class name cannot be empty.", "error")
            return render_template("admin/class_form.html", yoga_class=yc), 400

        dup = YogaClass.query.filter(
            db.func.lower(YogaClass.name) == name.lower(),
            YogaClass.id != yc.id,
        ).first()
        if dup:
            flash("Another class already uses that name.", "error")
            return render_template("admin/class_form.html", yoga_class=yc), 400

        thumb_file = request.files.get("thumbnail")
        if thumb_file and thumb_file.filename:
            try:
                saved = validate_and_save_thumbnail(thumb_file)
                if saved:
                    yc.thumbnail_path = saved
            except StorageValidationError as exc:
                flash(str(exc), "error")
                return render_template("admin/class_form.html", yoga_class=yc), 400

        yc.name = name
        yc.description = description
        yc.status = status
        log_activity("CLASS_UPDATED", f"Updated class '{yc.name}'", class_id=yc.id)
        db.session.commit()
        flash(f"Class '{yc.name}' updated.", "success")
        return redirect(url_for("classes.list_classes"))

    return render_template("admin/class_form.html", yoga_class=yc)


@classes_bp.route("/<int:class_id>/delete", methods=["POST"])
@admin_required
def delete_class(class_id: int):
    yc = db.session.get(YogaClass, class_id)
    if yc is None:
        flash("Class not found.", "error")
        return redirect(url_for("classes.list_classes"))

    if yc.video_count > 0:
        flash(
            f"Cannot delete '{yc.name}' while it still contains {yc.video_count} video(s). Delete or move its videos first.",
            "error",
        )
        return redirect(url_for("classes.list_classes"))

    name = yc.name
    db.session.delete(yc)
    log_activity("CLASS_DELETED", f"Deleted class '{name}'")
    db.session.commit()
    flash(f"Class '{name}' deleted.", "success")
    return redirect(url_for("classes.list_classes"))


@classes_bp.route("/<int:class_id>/videos")
@admin_required
def class_videos(class_id: int):
    yc = db.session.get(YogaClass, class_id)
    if yc is None:
        flash("Class not found.", "error")
        return redirect(url_for("classes.list_classes"))

    videos = yc.videos.order_by(db.text("created_at DESC")).all()
    return render_template("admin/class_videos.html", yoga_class=yc, videos=videos)
