from flask import Flask, jsonify, render_template, request

from config import Config

from .extensions import db
from .services import RegError


def create_app():
    app = Flask(
        __name__,
        template_folder="../../frontend/templates",
        static_folder="../../frontend/static",
    )
    app.config.from_object(Config)
    db.init_app(app)

    from . import models  # noqa: F401
    from .api import api_bp
    from .pages import pages_bp

    app.register_blueprint(api_bp)
    app.register_blueprint(pages_bp)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.errorhandler(RegError)
    def handle_reg_error(err):
        return jsonify(error=err.msg), err.code

    @app.errorhandler(404)
    def not_found(_err):
        if request.path.startswith("/api/"):
            return jsonify(error="Yeh route ya record maujood nahi hai."), 404
        return render_template("page.html", page="notfound", user=None, exam_id=None), 404

    @app.errorhandler(500)
    def server_error(_err):
        if request.path.startswith("/api/"):
            return jsonify(error="Server par masla aya. Thodi dair baad dobara try karein."), 500
        return render_template("page.html", page="error", user=None, exam_id=None), 500

    return app
