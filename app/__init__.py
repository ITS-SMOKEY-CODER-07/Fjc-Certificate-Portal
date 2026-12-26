from pathlib import Path

from flask import Flask, render_template
from flask_login import LoginManager
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import event

from app.config import Config

db = SQLAlchemy()
migrate = Migrate()
login_manager = LoginManager()
csrf = CSRFProtect()
login_manager.login_view = "auth.login"
login_manager.login_message_category = "warning"


@login_manager.user_loader
def load_user(user_id):
    from app.models.user import User

    return db.session.get(User, user_id)


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)
    image_folder = Path(app.static_folder) / "images"
    logo_png = image_folder / "des_logo.png"
    logo_jpg = image_folder / "des_logo.jpg"
    if logo_png.is_file():
        app.jinja_env.globals["institution_logo"] = "images/des_logo.png"
    elif logo_jpg.is_file():
        app.jinja_env.globals["institution_logo"] = "images/des_logo.jpg"
    else:
        app.jinja_env.globals["institution_logo"] = "images/des_crest.svg"

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)

    with app.app_context():
        from app import models  # noqa: F401

        def issued_certificate_count():
            from app.models import Certificate

            return db.session.query(Certificate.id).count()

        app.jinja_env.globals["issued_certificate_count"] = issued_certificate_count

        @event.listens_for(db.engine, "connect")
        def enable_sqlite_foreign_keys(connection, _connection_record):
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    from app.commands import register_commands
    from app.routes.admin import admin
    from app.routes.auth import auth
    from app.routes.certificates import certificates
    from app.routes.faculty import faculty
    from app.routes.student import student
    from app.routes.verification import verification

    app.register_blueprint(auth)
    app.register_blueprint(student)
    app.register_blueprint(faculty)
    app.register_blueprint(admin)
    app.register_blueprint(certificates)
    app.register_blueprint(verification)
    register_commands(app)

    @app.get("/")
    def home():
        return render_template("home.html")

    @app.errorhandler(403)
    def forbidden(_error):
        return render_template("403.html"), 403

    return app
