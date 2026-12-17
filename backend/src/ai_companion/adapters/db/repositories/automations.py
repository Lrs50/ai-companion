from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_companion.adapters.db.models import AutomationRuleRow
from ai_companion.domain.automations import AutomationRule


def _to_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _to_domain(row: AutomationRuleRow) -> AutomationRule:
    return AutomationRule(
        id=row.id,
        user_id=row.user_id,
        name=row.name,
        event_source=row.event_source,
        event_type=row.event_type,
        instruction=row.instruction,
        enabled=row.enabled,
        last_triggered_at=(
            _to_utc(row.last_triggered_at) if row.last_triggered_at is not None else None
        ),
        created_at=_to_utc(row.created_at),
        updated_at=_to_utc(row.updated_at),
    )


class SqlAutomationRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def list_rules(self, *, user_id: str) -> list[AutomationRule]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(AutomationRuleRow)
                .where(AutomationRuleRow.user_id == user_id)
                .order_by(AutomationRuleRow.created_at.asc())
            )
            return [_to_domain(row) for row in result.scalars().all()]

    async def list_matching_rules(
        self,
        *,
        user_id: str,
        event_source: str,
        event_type: str,
    ) -> list[AutomationRule]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(AutomationRuleRow)
                .where(
                    AutomationRuleRow.user_id == user_id,
                    AutomationRuleRow.enabled.is_(True),
                    or_(
                        AutomationRuleRow.event_source == event_source,
                        AutomationRuleRow.event_source == "*",
                    ),
                    or_(
                        AutomationRuleRow.event_type == event_type,
                        AutomationRuleRow.event_type == "*",
                    ),
                )
                .order_by(AutomationRuleRow.created_at.asc())
            )
            return [_to_domain(row) for row in result.scalars().all()]

    async def create_rule(self, rule: AutomationRule) -> AutomationRule:
        async with self._session_factory() as session:
            row = AutomationRuleRow(
                id=rule.id,
                user_id=rule.user_id,
                name=rule.name,
                event_source=rule.event_source,
                event_type=rule.event_type,
                instruction=rule.instruction,
                enabled=rule.enabled,
                last_triggered_at=rule.last_triggered_at,
                created_at=rule.created_at,
                updated_at=rule.updated_at,
            )
            session.add(row)
            await session.commit()
            return _to_domain(row)

    async def get_rule(self, *, user_id: str, rule_id: str) -> AutomationRule | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(AutomationRuleRow).where(
                    AutomationRuleRow.user_id == user_id,
                    AutomationRuleRow.id == rule_id,
                )
            )
            row = result.scalar_one_or_none()
            return _to_domain(row) if row is not None else None

    async def update_rule(self, rule: AutomationRule) -> AutomationRule:
        async with self._session_factory() as session:
            result = await session.execute(
                select(AutomationRuleRow).where(
                    AutomationRuleRow.user_id == rule.user_id,
                    AutomationRuleRow.id == rule.id,
                )
            )
            row = result.scalar_one_or_none()
            if row is None:
                return await self.create_rule(rule)
            row.name = rule.name
            row.event_source = rule.event_source
            row.event_type = rule.event_type
            row.instruction = rule.instruction
            row.enabled = rule.enabled
            row.last_triggered_at = rule.last_triggered_at
            row.updated_at = rule.updated_at
            await session.commit()
            return _to_domain(row)

    async def delete_rule(self, *, user_id: str, rule_id: str) -> bool:
        async with self._session_factory() as session:
            result = await session.execute(
                select(AutomationRuleRow).where(
                    AutomationRuleRow.user_id == user_id,
                    AutomationRuleRow.id == rule_id,
                )
            )
            row = result.scalar_one_or_none()
            if row is None:
                return False
            await session.delete(row)
            await session.commit()
            return True
