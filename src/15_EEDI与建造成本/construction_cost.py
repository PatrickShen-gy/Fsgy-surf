"""按工程量与课程预算单价估算建造成本。"""
from math import fsum

from fsgy_surf.config.case import positive


def estimate_cost(settings, quantities, capacity_dwt_t):
    rows = []
    for item in settings['items']:
        name = item['name']
        if 'quantity_ref' in item:
            ref = item['quantity_ref']
            if ref not in quantities:
                raise ValueError(f'{name} 的工程量来源无效（{ref}）。')
            quantity, unit, basis = quantities[ref]
        else:
            quantity = positive(item['quantity'], f'{name}的工程量', allow_zero=True)
            unit, basis = item['unit'], item.get('quantity_basis', '算例设备数量或包干工程量')
        price = positive(item['unit_price_CNY'], f'{name}的预算单价', allow_zero=True)
        rows.append(dict(category=item['category'], name=name, quantity=quantity, unit=unit,
                         quantity_basis=basis, unit_price_CNY=price,
                         price_basis=item.get('price_basis', settings['price_basis']),
                         amount_CNY=quantity * price))
    if not rows:
        raise ValueError('建造概算需要至少一项工程量和单价。')
    direct = fsum(row['amount_CNY'] for row in rows)
    fraction = positive(settings.get('contingency_fraction', 0.), '不可预见费率', allow_zero=True)
    contingency = direct * fraction
    total = direct + contingency
    return dict(price_year=settings['price_year'], price_basis=settings['price_basis'],
                scope=settings['scope'], currency='CNY', capacity_dwt_t=capacity_dwt_t,
                items=rows, direct_CNY=direct, contingency_fraction=fraction,
                contingency_CNY=contingency, total_CNY=total,
                unit_cost_CNY_per_dwt=total / capacity_dwt_t)
