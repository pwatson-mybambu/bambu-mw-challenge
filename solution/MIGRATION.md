# Zero-Downtime Migration Strategy

## Overview

This document outlines the strategy for migrating the notification functionality from the Django monolith to the new notification microservice with zero downtime.

## Migration Phases

### Phase 1: Dual Write Setup (Week 1)
**Objective**: Set up dual writing to both monolith and microservice

#### Steps:
1. **Deploy microservice infrastructure**
   ```bash
   # Deploy notification service alongside monolith
   docker-compose -f docker-compose.migration.yml up -d
   ```

2. **Implement event-driven dual write**
   ```python
   # In Django monolith - add after existing notification code
   async def send_notification_dual_write(user_id, template_name, context):
       # Original monolith logic
       old_result = original_send_notification(user_id, template_name, context)
       
       # Send to microservice asynchronously (fire-and-forget)
       try:
           await notify_microservice(user_id, template_name, context)
       except Exception as e:
           # Log but don't fail the original request
           logger.warning(f"Microservice notification failed: {e}")
       
       return old_result
   ```

3. **Data synchronization script**
   ```python
   # Sync existing data to microservice database
   python manage.py migrate_notification_data --batch-size=1000
   ```

#### Success Criteria:
- [ ] Microservice receives all new notifications
- [ ] Historical data synchronized
- [ ] No impact on existing functionality
- [ ] Monitoring shows dual write working

### Phase 2: Read Migration with Feature Flags (Week 2)
**Objective**: Gradually migrate read operations to microservice

#### Steps:
1. **Implement feature flags**
   ```python
   # In Django settings
   FEATURE_FLAGS = {
       'use_notification_microservice_read': {
           'percentage': 0,  # Start with 0%
           'users': [],      # Specific test users
       }
   }
   ```

2. **Create adapter pattern in monolith**
   ```python
   class NotificationReader:
       def get_user_notifications(self, user_id, **kwargs):
           if should_use_microservice('use_notification_microservice_read', user_id):
               return self.microservice_client.get_user_notifications(user_id, **kwargs)
           else:
               return self.monolith_service.get_user_notifications(user_id, **kwargs)
   ```

3. **Gradual rollout schedule**
   - Day 1-2: 5% of reads to microservice
   - Day 3-4: 25% of reads to microservice  
   - Day 5-6: 50% of reads to microservice
   - Day 7: 100% of reads to microservice

#### Success Criteria:
- [ ] Read performance matches or exceeds monolith
- [ ] Data consistency verified between systems
- [ ] Error rates remain stable
- [ ] 100% reads from microservice

### Phase 3: Write Migration (Week 3)
**Objective**: Migrate write operations to microservice

#### Steps:
1. **Implement write feature flag**
   ```python
   FEATURE_FLAGS = {
       'use_notification_microservice_write': {
           'percentage': 0,
           'users': [],
       }
   }
   ```

2. **Update notification sender**
   ```python
   async def send_notification(user_id, template_name, context):
       if should_use_microservice('use_notification_microservice_write', user_id):
           return await self.microservice_client.send_notification(
               user_id, template_name, context
           )
       else:
           # Still dual write during transition
           result = await self.monolith_service.send_notification(
               user_id, template_name, context
           )
           # Continue logging to microservice for audit
           await self.microservice_client.log_notification(result)
           return result
   ```

3. **Gradual rollout schedule**
   - Day 1-2: 10% of writes to microservice
   - Day 3-4: 50% of writes to microservice
   - Day 5-7: 100% of writes to microservice

#### Success Criteria:
- [ ] All writes go through microservice
- [ ] Provider integrations working correctly
- [ ] Retry logic and circuit breakers functioning
- [ ] No increase in failed notifications

### Phase 4: Cleanup (Week 4)
**Objective**: Remove old notification code from monolith

#### Steps:
1. **Stop dual writing**
   - Remove dual write logic from monolith
   - Update all notification calls to use microservice

2. **Data cleanup**
   ```python
   # Archive old notification data
   python manage.py archive_old_notifications --older-than=30d
   
   # Remove old notification tables (after backup)
   # python manage.py migrate notifications zero
   ```

3. **Remove old code**
   - Delete notification models from monolith
   - Remove notification service classes
   - Update imports across codebase
   - Remove notification-related tests

#### Success Criteria:
- [ ] No notification code remains in monolith
- [ ] All tests passing
- [ ] Monitoring shows microservice handling 100% of load
- [ ] Old data archived/backed up

## Data Migration Details

### Database Schema Mapping

#### Template Migration
```sql
-- Source (Django monolith)
SELECT id, name, subject, body, type, variables, created_at, updated_at
FROM notifications_notificationtemplate;

-- Target (Microservice) 
INSERT INTO notification_templates (id, name, subject, body, type, variables, created_at, updated_at)
VALUES (...);
```

#### Log Migration
```sql
-- Source with user context
SELECT 
    nl.id, nl.user_id, nl.template_id, nl.type, nl.status,
    nl.sent_at, nl.error_message, nl.metadata, nl.created_at,
    u.email, up.phone_number, up.device_token
FROM notifications_notificationlog nl
JOIN auth_user u ON nl.user_id = u.id
LEFT JOIN identity_userprofile up ON u.id = up.user_id;

-- Target
INSERT INTO notification_logs (...)
VALUES (...);
```

#### Preferences Migration  
```sql
-- Source
SELECT user_id, email_enabled, sms_enabled, push_enabled,
       quiet_hours_start, quiet_hours_end, 
       max_emails_per_day, max_sms_per_day, updated_at
FROM notifications_userpreference;

-- Target
INSERT INTO user_preferences (...)
VALUES (...);
```

### Data Consistency Verification

#### Verification Script
```python
async def verify_data_consistency():
    """Verify data consistency between monolith and microservice"""
    
    # Template count verification
    monolith_template_count = await get_monolith_template_count()
    microservice_template_count = await get_microservice_template_count()
    assert monolith_template_count == microservice_template_count
    
    # Recent logs verification (last 7 days)
    recent_cutoff = datetime.now() - timedelta(days=7)
    monolith_logs = await get_monolith_logs_since(recent_cutoff)
    microservice_logs = await get_microservice_logs_since(recent_cutoff)
    
    for monolith_log in monolith_logs:
        microservice_log = find_matching_log(microservice_logs, monolith_log)
        verify_log_fields_match(monolith_log, microservice_log)
    
    print("✅ Data consistency verification passed")
```

## Rollback Procedures

### Emergency Rollback (Phase 2/3)
If issues arise during read/write migration:

1. **Immediate rollback**
   ```python
   # Set feature flag to 0%
   FEATURE_FLAGS['use_notification_microservice_read']['percentage'] = 0
   FEATURE_FLAGS['use_notification_microservice_write']['percentage'] = 0
   ```

2. **Monitor for stabilization**
   - Check error rates return to baseline
   - Verify notification throughput restored
   - Monitor user-facing metrics

3. **Root cause analysis**
   - Examine microservice logs
   - Check database performance
   - Review circuit breaker states

### Complete Rollback (Phase 4)
If major issues discovered after cleanup:

1. **Restore database tables**
   ```bash
   # Restore from backup
   pg_restore -h localhost -U postgres notification_backup.sql
   ```

2. **Revert code changes**
   ```bash
   # Checkout previous version
   git checkout migration-phase-3
   ```

3. **Re-enable monolith notifications**
   - Deploy old notification service code
   - Update configuration
   - Run database migrations

## Monitoring & Alerts

### Key Metrics to Watch
- **Notification success rate**: Should remain >99%
- **Response latency**: P95 should be <2s
- **Error rate**: Should remain <0.1%
- **Queue depth**: Should not grow unbounded
- **Database connections**: Monitor pool utilization

### Critical Alerts
```yaml
alerts:
  - name: NotificationSuccessRateLow
    condition: notification_success_rate < 0.99
    severity: critical
    
  - name: NotificationLatencyHigh  
    condition: notification_p95_latency > 2000ms
    severity: warning
    
  - name: MicroserviceDown
    condition: up{job="notification-service"} == 0
    severity: critical
```

## Performance Considerations

### Expected Improvements
- **Latency**: 30-40% improvement due to dedicated resources
- **Throughput**: 2-3x improvement with async processing
- **Reliability**: Better fault isolation and retry logic
- **Scalability**: Independent scaling of notification logic

### Load Testing
Before each phase, run load tests:

```bash
# Test notification sending
wrk -t12 -c400 -d30s -s notification-load-test.lua http://localhost:8000/api/v1/notifications/send

# Test read performance  
wrk -t8 -c200 -d30s http://localhost:8000/api/v1/notifications/user/123
```

## Timeline & Resources

### Timeline Summary
- **Phase 1** (Dual Write): 1 week
- **Phase 2** (Read Migration): 1 week  
- **Phase 3** (Write Migration): 1 week
- **Phase 4** (Cleanup): 1 week
- **Total**: 4 weeks

### Required Resources
- **Engineering**: 2 senior engineers, 1 DevOps engineer
- **QA**: 1 QA engineer for testing
- **Monitoring**: 24/7 monitoring during migration
- **Database**: Staging environment for testing

### Risk Mitigation
- **Backup Strategy**: Full database backups before each phase
- **Canary Deployment**: Gradual rollout percentages
- **Feature Flags**: Instant rollback capability
- **Load Testing**: Validate performance before production
- **24/7 Monitoring**: Engineering on-call during migration