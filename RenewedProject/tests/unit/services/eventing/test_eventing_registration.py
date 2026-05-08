"""Tests for Phase 6 D-09 eventing registration.

Per Phase 6 ``02_decisions_log.md`` D-05 (Services use EventNames.X +
injected EventPublisher) + D-09 (canonical registration).
"""

from __future__ import annotations

import pytest

from services.eventing import (
    SERVICES_EVENT_DEFINITIONS,
    register_services_events,
)
from shared_primitives.events.event_names import EventNames
from shared_primitives.events.event_registry import (
    DuplicateEventNameError,
    EventRegistry,
)


class TestServicesEventDefinitions:
    """Verify the SERVICES_EVENT_DEFINITIONS tuple is complete + correct."""

    def test_definitions_tuple_is_non_empty(self) -> None:
        assert len(SERVICES_EVENT_DEFINITIONS) >= 20, (
            f'Expected at least 20 Phase 6 events; got {len(SERVICES_EVENT_DEFINITIONS)}'
        )

    def test_every_definition_uses_eventnames_constant(self) -> None:
        """Each EventDefinition.event_name must match a string in EventNames
        (no raw string literals — Phase 6 D-05 + D-09).
        """
        # Build set of all values in EventNames.
        eventnames_values = {
            getattr(EventNames, attr)
            for attr in dir(EventNames)
            if not attr.startswith('_') and isinstance(getattr(EventNames, attr), str)
        }
        for definition in SERVICES_EVENT_DEFINITIONS:
            assert definition.event_name in eventnames_values, (
                f'EventDefinition for {definition.event_name!r} does not match any '
                f'EventNames constant — Phase 6 D-09 violation'
            )

    def test_every_definition_owner_is_services(self) -> None:
        """Phase 6 D-05: Services-emitted events MUST have owner_layer='services'."""
        for definition in SERVICES_EVENT_DEFINITIONS:
            assert definition.owner_layer == 'services', (
                f'{definition.event_name}: owner_layer must be "services", '
                f'got {definition.owner_layer!r}'
            )

    def test_every_definition_has_payload_schema(self) -> None:
        """Each event MUST have a frozen-dataclass payload schema (not the
        Phase 1 `_PendingPayloadSchema` placeholder).
        """
        for definition in SERVICES_EVENT_DEFINITIONS:
            schema_name = definition.payload_schema.__name__
            assert not schema_name.startswith('_Pending'), (
                f'{definition.event_name}: payload schema is still a placeholder '
                f'({schema_name}) — Phase 6 D-09 requires concrete schemas'
            )
            # All schemas live in services.eventing.payloads.
            assert definition.payload_schema.__module__ == 'services.eventing.payloads', (
                f'{definition.event_name}: payload schema {schema_name} not in '
                f'services.eventing.payloads'
            )


class TestRegisterServicesEvents:
    """Verify register_services_events() integrates with EventRegistry."""

    def test_registration_succeeds_on_fresh_registry(self) -> None:
        registry = EventRegistry()
        register_services_events(registry)
        # Every Phase 6 event is now in the registry.
        for definition in SERVICES_EVENT_DEFINITIONS:
            assert registry.has(definition.event_name), (
                f'{definition.event_name} missing from registry after register_services_events()'
            )

    def test_double_registration_raises_duplicate(self) -> None:
        registry = EventRegistry()
        register_services_events(registry)
        with pytest.raises(DuplicateEventNameError):
            register_services_events(registry)

    def test_registered_definition_lookup_round_trip(self) -> None:
        registry = EventRegistry()
        register_services_events(registry)
        # Spot check one: CASES_ADDED.
        cases_added = registry.get(EventNames.CASES_ADDED)
        assert cases_added.owner_layer == 'services'
        assert cases_added.payload_schema.__name__ == 'CasesAddedPayload'

    def test_phase6_d09_new_event_names_are_registered(self) -> None:
        """Verify the 6 event names added in Phase 6 D-09 are registered."""
        registry = EventRegistry()
        register_services_events(registry)
        for new_event in (
            EventNames.BACKUP_STARTED,
            EventNames.DR_DRILL_STARTED,
            EventNames.MIDNIGHT_RESET_REQUESTED,
            EventNames.DEAD_LETTER_DISPOSED,
            EventNames.NOTIFICATION_CYCLE_COMPLETED,
            EventNames.NOTIFICATION_SUPPRESSED,
        ):
            assert registry.has(new_event), f'Phase 6 D-09 new event {new_event!r} not registered'
