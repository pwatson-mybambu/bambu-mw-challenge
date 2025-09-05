# User Notification History — Optimization Plan

## 1) Performance issues (in the original code)
- Loads **all templates** upfront (most unused).
- **N+1 queries** for logs per template.
- **N+1 queries** for the **same user** per log.
- **N+1 queries** for **preferences** per log.
- **No pagination** (unbounded memory/latency).
- No **projection** (fetches unnecessary columns).
- No **prefetch/select_related** (missed cheap JOINs).
- No **caching**.
- Missing **indexes** for common filters.

---

## 2) Optimized solution (Django ORM, single pass + pagination + projection)
```python
from django.core.cache import cache
from django.utils.timezone import now

def get_user_notification_history(user_id, start_date, end_date, *, page=1, page_size=50, use_cache=True):
    key = f"notif_hist:v1:u={user_id}:s={int(start_date.timestamp())}:e={int(end_date.timestamp())}:p={page}:ps={page_size}"
    if use_cache:
        cached = cache.get(key)
        if cached is not None:
            return cached

    # Fetch once (no per-row lookups)
    user = User.objects.only("id", "email").filter(id=user_id).first()
    pref = UserPreference.objects.only("user_id", "email_enabled", "sms_enabled").filter(user_id=user_id).first()

    email = user.email if user else ""
    email_enabled = bool(pref.email_enabled) if pref else False
    sms_enabled = bool(pref.sms_enabled) if pref else False

    # Single logs query, JOIN template, project only needed fields, deterministic order
    base = (
        NotificationLog.objects
        .filter(user_id=user_id, sent_at__gte=start_date, sent_at__lte=end_date)
        .select_related("template")
        .only("id", "status", "sent_at", "template__name")
        .order_by("-sent_at", "-id")
    )
    total = base.count()
    offset = max(page - 1, 0) * page_size
    logs = list(base[offset: offset + page_size])

    items = [
        {
            "template_name": (log.template.name if log.template_id else ""),
            "user_email": email,
            "sent_at": log.sent_at,
            "status": log.status,
            "preferences": {"email": email_enabled, "sms": sms_enabled},
        }
        for log in logs
    ]

    result = {"total": total, "items": items, "page": page, "page_size": page_size, "generated_at": now().isoformat()}
    if use_cache:
        cache.set(key, result, timeout=300)

    return result
```

---

## 3) Database indexes (PostgreSQL-friendly)
**Django model Meta:**
```python
from django.db import models

class NotificationLog(models.Model):
    class Meta:
        indexes = [
            models.Index(fields=["user_id", "sent_at"], name="idx_log_user_sentat"),
            models.Index(fields=["user_id", "template_id", "sent_at"], name="idx_log_user_tpl_sentat"),
        ]
```

**Consistency helpers:**
- Make `UserPreference.user_id` unique (OneToOne or UniqueConstraint).
- Optional partial index if you mostly query sent logs:
  ```sql
  CREATE INDEX CONCURRENTLY idx_log_user_sentat_sent
  ON notification_log (user_id, sent_at DESC) WHERE status = 'sent';
  ```

---

## 4) Caching strategy
- **Cache**: page results (5 min TTL), `User(id→email)` & `UserPreference(user_id→flags)` (5–15 min), `Template(id→name)` (1–6 h).
- **Keys**: include `(user_id, start, end, page, page_size)`; optionally add a per-user **bump token** to invalidate on writes.
- **Invalidation**: on `NotificationLog` or `UserPreference` changes, increment `notif_hist_bump:u=<user_id>` and include in cache keys.

---

## 5) Benchmarks (expected)
| Metric                 | Original               | Optimized                            |
|------------------------|------------------------|--------------------------------------|
| Query count            | ~`1 + T + 2N`          | ~`3` (user + pref + logs+JOIN)       |
| Latency                | High, grows with N/T   | Low, stable vs. N/T                  |
| Memory                 | Unbounded (no paging)  | Bounded by `page_size`               |
