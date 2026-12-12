"""base_b.py - stage B's part of the base state (tests.py BASE, tests_b.py): every stage B writable an operator or a
test sets -> the value its fallback must have, as make_site_b.py / make_sim_b.py generate it (from site.json and
chargers.json). tests.py imports it when it is there, so a stage A restore also puts stage B's inputs back.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = json.load(open(os.path.join(HERE, 'site.json')))
CFG = json.load(open(os.path.join(HERE, 'chargers.json')))

_pk, _tar, _pv, _hw = SITE['peak'], SITE['tariff'], SITE['pv'], SITE['hot_water']
BASE_B = {
    # test inputs (make_sim_b.py): stage A's bench, nothing clock-driven, the price profile complete
    'Test/Bldg_Mode': 0.0, 'Test/Bldg_kW': 50.0, 'Test/Bldg_Step_kW': 0.0, 'Test/Cloud': 0.0, 'Test/PV_kWp': float(_pv['kwp']),
    'Test/HW_Draw_kW': float(_hw['draw_kw']), 'Test/Reg_Set_Meter': 0.0, 'Test/Reg_Set_Wh': 0.0, 'Test/Arrivals': False,
    'Test/Heat_Dem': False, 'Test/Vent_Dem': False, 'Test/Reg_Set': False, 'Test/Month_Roll': False,
    'Test/Tomorrow_Ok': True, 'Test/Price_Invalid': False, 'Test/Price_Reload': False,
    # operator values (make_site_b.py)
    'Peak/Limit_kW': float(_pk['limit_kw']), 'Peak/Period_min': float(_pk['period_min']), 'Peak/Shed_Pct': float(_pk['shed_pct']),
    'Peak/Shed_S': float(_pk['shed_s']), 'Peak/Restore_Pct': float(_pk['restore_pct']), 'Peak/Restore_S': float(_pk['restore_s']),
    'Peak/Block_S': float(_pk['block_s']), 'Peak/Raise_To_Month_Peak': bool(_pk['raise_to_month_peak']),
    'Price/Price_Src': 0.0, 'Price/Margin_c': float(_tar['margin_c']), 'Price/Fee_c': float(_tar['network_fee_c']),
    'Price/Tax_c': float(_tar['tax_c']), 'Price/Export_Fee_c': float(_tar['export_fee_c']),
    'Sched/Plan_Margin_Pct': float(_pk['plan_margin_pct']), 'Sched/EV_kW_3ph': float(SITE['ev']['kw_3ph']),
    'Sched/EV_kW_1ph': float(SITE['ev']['kw_1ph']), 'Sched/Stop_Lead_S': 5.0, 'Sched/Log_Page': 0.0,
    'PV/Start_kW': float(_pv['start_kw']), 'PV/Start_kW_1ph': float(_pv['start_kw_1ph']), 'PV/Stop_kW': float(_pv['stop_kw']),
    'PV/Stop_kW_1ph': float(_pv['stop_kw_1ph']), 'PV/Start_S': float(_pv['start_s']), 'PV/Stop_S': float(_pv['stop_s']),
    'KPI/CO2_g_kWh': float(_tar['co2_g_kwh']), 'Loads/HW_Hyst': float(_hw['hyst_k']),
}
for _c in CFG['chargers']:
    BASE_B[_c['id'] + '/Budget/PV_Mode'] = 0.0
for _m in SITE['meters']:
    BASE_B['Meters/%s_Repl_Old' % _m['id']] = 0.0
    BASE_B['Meters/%s_Repl_New' % _m['id']] = 0.0
