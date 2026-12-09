FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home polygon && mkdir /data && chown polygon:polygon /data
COPY bot.py design.py identity.py identity_ui.py brand_migration.py entry_panels.py core.py experience.py editorial.py editorial_delivery.py publication_access.py publication_hooks.py knowledge.py knowledge_catalog.py knowledge_ui.py learning.py learning_catalog.py learning_ui.py community_roles.py community_ui.py verification.py verification_ui.py verification_grant.py verification_service.py staff_appointments.py role_names.py topology_migration.py directory_ui.py moderation.py moderation_ui.py desk.py desk_ui.py culture.py culture_ui.py voice.py voice_ui.py events.py events_ui.py opportunities.py opportunities_catalog.py opportunities_ui.py observatory.py observatory_ui.py challenges.py challenge_ui.py challenge_catalog.py challenge_forum.py challenge_forum_ui.py learning_drills.py learning_drills_ui.py learning_journey.py learning_journey_ui.py learning_practice.py learning_review.py learning_review_ui.py runtime_lock.py recovery.py navigator.py navigator_ui.py permission_audit.py permission_audit_ui.py recognition.py recognition_ui.py intelligence.py intelligence_ui.py gateway.py gateway_ui.py event_notifications.py event_notifications_ui.py worker_health.py worker_health_ui.py audit_stream.py audit_stream_ui.py guard.py guard_containment.py guard_links.py guard_ui.py guard_reactions.py audit_sources.py audit_retention.py digests.py digest_ui.py run.py production.py prepare_upgrade.py ./
COPY assets/brand/ ./assets/brand/
USER polygon
ENV POLYGON_DATA=/data POLYGON_INSTALLER=/installer PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
CMD ["python","run.py"]
