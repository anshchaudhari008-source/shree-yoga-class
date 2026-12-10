"""Global HTTP error handlers with Shree Yoga Class branding."""

from __future__ import annotations

from flask import Flask, jsonify, render_template, request


def register_error_handlers(app: Flask) -> None:
    @app.errorhandler(403)
    def forbidden(error):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Access forbidden"}), 403
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(error):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Resource not found"}), 404
        return render_template("errors/404.html"), 404

    @app.errorhandler(413)
    def payload_too_large(error):
        max_mb = app.config.get("MAX_VIDEO_UPLOAD_MB", 500)
        msg = f"Uploaded file exceeds the maximum limit of {max_mb} MB."
        if request.headers.get("X-Requested-With") == "XMLHttpRequest" or request.path.startswith("/api/"):
            return jsonify({"ok": False, "error": msg}), 413
        return render_template("errors/500.html", custom_message=msg), 413

    @app.errorhandler(429)
    def rate_limited(error):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Too many requests. Please wait a moment."}), 429
        return (
            render_template(
                "errors/403.html",
                custom_message="Too many attempts. Please wait a minute and try again.",
            ),
            429,
        )

    @app.errorhandler(500)
    def server_error(error):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Internal server error"}), 500
        return render_template("errors/500.html"), 500
