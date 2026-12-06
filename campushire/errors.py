from flask import flash, redirect, render_template, request, url_for


def register_error_handlers(app):
    """Register custom error handlers with user-friendly claymorphism error templates."""

    @app.errorhandler(400)
    def bad_request(error):
        return render_template("errors/400.html", error=error), 400

    @app.errorhandler(403)
    def forbidden(error):
        return render_template("errors/403.html", error=error), 403

    @app.errorhandler(404)
    def not_found(error):
        return render_template("errors/404.html", error=error), 404

    @app.errorhandler(413)
    def file_too_large(error):
        flash("Upload failed: File exceeds the maximum allowed size of 2 MB.", "danger")
        return redirect(request.referrer or url_for("public.index"))

    @app.errorhandler(500)
    def internal_error(error):
        return render_template("errors/500.html", error=error), 500
