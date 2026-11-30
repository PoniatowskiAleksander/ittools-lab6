import json

import pytest

from src.manager import Manager
from src.models import Bill, Parameters, Transfer


@pytest.mark.parametrize('bill_amounts', [
    [760.0, 150.0],     # 910 zł, jak w data/bills.json
    [900.0],            # dzieli się równo na 3 lokatorów
    [1000.0],           # nie dzieli się równo na 3 lokatorów
    [100.0],
    [0.01],             # mniej groszy niż lokatorów
    [],                 # brak rachunków
])
def test_tenants_total_due_equals_apartment_costs(bill_amounts):
    manager = Manager(Parameters())
    manager.bills = [
        Bill(
            apartment='apart-polanka',
            date_due='2025-02-15',
            settlement_year=2025,
            settlement_month=1,
            amount_pln=amount,
            type='rent'
        )
        for amount in bill_amounts
    ]
    apartment_settlement = manager.get_settlement('apart-polanka', 2025, 1)
    tenants_settlements = manager.create_tenants_settlements(apartment_settlement)
    assert tenants_settlements

    charges = [settlement.total_due_pln for settlement in tenants_settlements]

    # obciążenie musi być kwotą możliwą do zapłacenia (pełne grosze)
    for charge in charges:
        assert charge == round(charge, 2), f"Kwota {charge} zł nie jest w pełnych groszach"

    # żaden grosz nie może zniknąć ani się pojawić
    # (round usuwa tylko błąd dodawania liczb float, np. 0.1 + 0.2)
    assert round(sum(charges), 2) == round(sum(bill_amounts), 2)


# --- Lista dłużników (get_debtors) ---

def make_tenant(name, apartment, rent):
    return {
        'name': name,
        'apartment': apartment,
        'room': 'room-1',
        'rent_pln': rent,
        'deposit_pln': 2000.0,
        'date_agreement_from': '2025-01-01',
        'date_agreement_to': '2025-12-31'
    }


def make_apartment(key):
    return {'key': key, 'name': key, 'location': 'Testowa 1', 'area_m2': 50, 'rooms': {}}


@pytest.fixture
def manager(tmp_path):
    # własne dane testowe w katalogu tymczasowym, niezależne od katalogu data
    data = {
        'apartments': {key: make_apartment(key) for key in ['apart-a', 'apart-b']},
        'tenants': {
            'tenant-1': make_tenant('Anna Test', 'apart-a', 1000.0),
            'tenant-2': make_tenant('Bartek Test', 'apart-a', 1200.0),
            'tenant-3': make_tenant('Celina Test', 'apart-b', 900.0),
        },
        'transfers': [],
        'bills': []
    }
    paths = {}
    for name, content in data.items():
        path = tmp_path / f'{name}.json'
        path.write_text(json.dumps(content), encoding='utf-8')
        paths[f'{name}_json_path'] = str(path)
    return Manager(Parameters(**paths))


def pay(manager, tenant, amount, month=1, year=2025):
    manager.transfers.append(Transfer(
        amount_pln=amount,
        date='2025-01-05',
        settlement_year=year,
        settlement_month=month,
        tenant=tenant
    ))


def debtor_names(manager, month=1, year=2025):
    return [tenant.name for tenant in manager.get_debtors('apart-a', month, year)]


def test_tenants_without_transfers_are_debtors(manager):
    # lokator z innego mieszkania (Celina) nie trafia na listę
    assert debtor_names(manager) == ['Anna Test', 'Bartek Test']


@pytest.mark.parametrize('amount, is_debtor', [
    (999.99, True),     # brakuje 1 grosza
    (1000.0, False),    # dokładnie czynsz
    (1500.0, False),    # nadpłata
])
def test_debtor_depends_on_paid_amount(manager, amount, is_debtor):
    pay(manager, 'tenant-1', amount)
    assert ('Anna Test' in debtor_names(manager)) == is_debtor


def test_partial_transfers_are_summed(manager):
    # 0.1 + 0.2 + 999.7 sprawdza też błąd dodawania liczb float
    for amount in [0.1, 0.2, 999.7]:
        pay(manager, 'tenant-1', amount)
    assert debtor_names(manager) == ['Bartek Test']


def test_transfers_for_other_period_are_ignored(manager):
    pay(manager, 'tenant-1', 1000.0, month=2)
    pay(manager, 'tenant-1', 1000.0, year=2024)
    pay(manager, 'tenant-1', 1000.0, month=None, year=None)
    assert 'Anna Test' in debtor_names(manager)


def test_no_debtors_when_everyone_paid(manager):
    pay(manager, 'tenant-1', 1000.0)
    pay(manager, 'tenant-2', 1200.0)
    assert debtor_names(manager) == []


def test_unknown_apartment(manager):
    assert manager.get_debtors('unknown', 1, 2025) is None


@pytest.mark.parametrize('month', [0, 13])
def test_invalid_month(manager, month):
    with pytest.raises(ValueError):
        manager.get_debtors('apart-a', month, 2025)
