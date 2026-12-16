"""Version 2 contracts for leveraged SINGLE/GRID plans; no implicit execution grant."""
import copy
import re
from decimal import Decimal

from agentrader.shared.validation import positive, exact_fields, timestamp


def validate_neutral(plan):
    exact_fields(plan,'schema_version plan_id version environment exchange product symbol position_mode direction mode created_at expires_at entry sizing stop targets management max_runs analysis_ref rationale execution grid','Neutral plan')
    if not isinstance(plan.get('execution'),dict) or not isinstance(plan.get('entry'),dict):
        raise ValueError('Neutral yürütme/giriş nesneleri gerekli.')
    if plan['entry'].get('condition')=='LIMIT':
        raise ValueError('Neutral başlangıç LIMIT tohumu kullanmaz; hücre limitleri derlemede oluşturulur.')
    if (plan.get('direction')!='NEUTRAL' or plan.get('position_mode')!='hedge' or
            plan.get('execution',{}).get('strategy')!='NEUTRAL_GRID'):
        raise ValueError('Neutral grid tek NEUTRAL planı ve hedge modu gerektirir.')
    exact_fields(plan.get('stop'),'lower upper','Neutral stop sınırları')
    exact_fields(plan.get('grid'),'lower upper intervals spacing anchor_price long_fraction short_fraction','Neutral grid')
    g=plan['grid'];lo,hi,anchor=map(lambda k:positive(g[k],k),('lower','upper','anchor_price'))
    low_stop,high_stop=positive(plan['stop']['lower'],'Alt stop'),positive(plan['stop']['upper'],'Üst stop')
    if not low_stop<lo<anchor<hi<high_stop or positive(plan['entry']['reference_price'],'Referans')!=anchor:
        raise ValueError('Neutral merkez referansla eşit; stoplar bandın dışında olmalı.')
    if type(g['intervals'])is not int or not 2<=g['intervals']<=20:
        raise ValueError('İlk neutral kapsamı 2–20 grid aralığı destekler.')
    if positive(g['long_fraction'],'LONG payı')+positive(g['short_fraction'],'SHORT payı')!=1:
        raise ValueError('Neutral tarafların bütçe payları toplamı 1 olmalı.')
    if plan.get('targets')!=[]:
        raise ValueError('Neutral çıkışları hücre hedefleri ve iki global stop sınırıyla tanımlanır; targets boş olmalı.')
    if not isinstance(plan.get('management'),dict) or plan['management'].get('trailing') is not None:
        raise ValueError('Neutral takip stopu bu kapsamda desteklenmiyor.')
    # Reuse all v2 identity, authorization, expiry, sizing and grid cycle rules.
    # These copies are validation views, never independent grants or sessions.
    for side in ('LONG','SHORT'):
        child=copy.deepcopy(plan);child['direction']=side;child['execution']['strategy']='GRID'
        child['grid']={k:g[k] for k in ('lower','upper','intervals','spacing')}
        child['stop']=plan['stop']['lower' if side=='LONG' else 'upper']
        child['targets']=[{'price':plan['stop']['upper' if side=='LONG' else 'lower'],'fraction':'1'}]
        validate_v2(child)
    return plan


def validate_v2(plan):
    if (isinstance(plan,dict) and (plan.get('direction')=='NEUTRAL' or
            isinstance(plan.get('execution'),dict) and plan['execution'].get('strategy')=='NEUTRAL_GRID')):
        return validate_neutral(plan)
    optional={'grid'}
    exact_fields({k:v for k,v in plan.items() if k not in optional},
        'schema_version plan_id version environment exchange product symbol position_mode direction mode created_at expires_at entry sizing stop targets management max_runs analysis_ref rationale execution',
        'Plan v2')
    if type(plan['schema_version']) is not int or plan['schema_version']!=2:
        raise ValueError('Plan v2 şeması gerekli.')
    if not isinstance(plan['plan_id'],str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',plan['plan_id']):
        raise ValueError('Plan kimliği geçersiz.')
    if type(plan['version']) is not int or plan['version']<1: raise ValueError('Sürüm geçersiz.')
    if (plan['environment'],plan['exchange'],plan['product'])!=('demo','binance','USD-M'):
        raise ValueError('Plan v2 yalnız demo Binance USD-M destekler.')
    if plan['position_mode'] not in ('one-way','hedge') or plan['direction'] not in ('LONG','SHORT'):
        raise ValueError('Yön veya hesap modu geçersiz.')
    if not isinstance(plan['symbol'],str) or not re.fullmatch(r'[A-Z0-9]{2,20}USDT',plan['symbol']):
        raise ValueError('Sembol geçersiz.')
    if plan['mode'] not in ('A','B'): raise ValueError('Yetki modu geçersiz.')
    created,expires=timestamp(plan['created_at']),timestamp(plan['expires_at'])
    if not 0<expires-created<=5*86400: raise ValueError('Geçerlilik en fazla beş gün olabilir.')
    execution=plan['execution']
    exact_fields(execution,'strategy leverage margin_mode','Yürütme')
    if execution['strategy'] not in ('SINGLE','GRID') or execution['margin_mode'] not in ('CROSSED','ISOLATED'):
        raise ValueError('Strateji veya teminat modu geçersiz.')
    if type(execution['leverage']) is not int or execution['leverage']<1:
        raise ValueError('Kaldıraç geçersiz.')
    entry=plan['entry']
    if not isinstance(entry,dict):raise ValueError('Giriş nesne olmalı.')
    exact_fields({k:v for k,v in entry.items() if k not in ('order_response_type','order_options','partial_fill','resting_price')},
                 'condition reference_price trigger_price max_drift_bps','Giriş')
    if 'order_response_type' in entry:
        if entry['order_response_type'] not in ('ACK','RESULT'):
            raise ValueError('Emir yanıt türü ACK veya RESULT olmalı.')
        if execution['strategy']!='SINGLE':
            raise ValueError('Emir yanıt tercihi yalnız SINGLE girişinde destekleniyor.')
    if entry['condition'] not in ('IMMEDIATE','LIMIT','MARK_AT_OR_BELOW','MARK_AT_OR_ABOVE'):
        raise ValueError('Giriş koşulu desteklenmiyor.')
    from agentrader.bot.entry_options import can_rest_at_limit, validate_options
    if 'order_options' in entry:
        validate_options(entry['order_options'])
        if execution['strategy']!='SINGLE' or entry['condition']!='LIMIT':
            raise ValueError('Normal emir seçenekleri yalnız SINGLE LIMIT girişindedir.')
    if 'resting_price' in entry and (
            entry['resting_price'] is not True or execution['strategy'] != 'SINGLE' or not can_rest_at_limit(entry)):
        raise ValueError('Bekleyen fiyat yalnız açık fiyatlı SINGLE GTC, GTD veya GTX girişinde kullanılabilir.')
    if 'partial_fill' in entry and (
            entry['partial_fill'] != 'KEEP' or execution['strategy'] != 'SINGLE'
            or entry['condition'] != 'LIMIT'
            or entry.get('order_options', {}).get('time_in_force', 'GTC') not in ('GTC', 'GTD', 'GTX')):
        raise ValueError('Kademeli dolum yalnız bekleyebilen SINGLE limit emirlerinde kullanılabilir.')
    ref=positive(entry['reference_price'],'Referans')
    if positive(entry['max_drift_bps'],'Tolerans')>100: raise ValueError('Tolerans en fazla 100 bps.')
    if entry['condition']=='IMMEDIATE':
        if entry['trigger_price'] is not None: raise ValueError('Anlık girişte tetik boş olmalı.')
    else: positive(entry['trigger_price'],'Tetik')
    exact_fields(plan['sizing'],'kind amount currency','Bütçe')
    if plan['sizing']['kind'] not in ('NOTIONAL','MARGIN','MAX_LOSS') or plan['sizing']['currency']!='USDT':
        raise ValueError('Bütçe türü açık ve USDT olmalı.')
    positive(plan['sizing']['amount'],'Bütçe')
    single = execution['strategy'] == 'SINGLE'
    stop = None if single and plan['stop'] is None else positive(plan['stop'], 'Stop')
    if stop is None and (plan['sizing']['kind'] == 'MAX_LOSS' or execution['margin_mode'] != 'ISOLATED'):
        raise ValueError('Azami kayıp hesabı ve Cross marjin için stop gerekli.')
    direction=1 if plan['direction']=='LONG' else -1
    if stop is not None and direction*(ref-stop)<=0: raise ValueError('Stop yönle uyumsuz.')
    targets=plan['targets']
    if not isinstance(targets,list) or not (0 if single else 1)<=len(targets)<=8:
        raise ValueError('Hedef sayısı stratejiyle uyuşmuyor.')
    previous=ref;total=Decimal(0)
    for target in targets:
        exact_fields(target,'price fraction','Hedef')
        price=positive(target['price'],'Hedef')
        total+=positive(target['fraction'],'Hedef payı')
        if direction*(price-previous)<=0: raise ValueError('Hedef sırası yönle uyumsuz.')
        previous=price
    if targets and total!=1: raise ValueError('Hedef payları toplamı 1 olmalı.')
    if entry['trigger_price'] is not None:
        trigger=positive(entry['trigger_price'],'Tetik')
        if (stop is not None and direction*(trigger-stop)<=0 or
                targets and direction*(Decimal(targets[0]['price'])-trigger)<=0):
            raise ValueError('Tetik fiyatı stop ve ilk hedef aralığında olmalı.')
    management=plan['management']
    if not isinstance(management,dict):
        raise ValueError('Yönetim nesne olmalı.')
    exact_fields({k:v for k,v in management.items() if k!='trailing'},
                 'break_even_after_target allow_scale_in allow_reverse allow_reentry','Yönetim')
    trailing=management.get('trailing')
    if trailing is not None:
        if not isinstance(trailing,dict):raise ValueError('Takip eden stop nesne olmalı.')
        exact_fields({k:v for k,v in trailing.items() if k!='native_stop'},'activation_price distance_bps min_step_bps','Takip eden stop')
        if 'native_stop' in trailing and (type(trailing['native_stop']) is not bool or execution['strategy']!='GRID'):
            raise ValueError('native_stop boolean olmalı ve yalnız yönlü GRID ile kullanılabilir.')
        activation=positive(trailing['activation_price'],'Takip etkinleşme fiyatı')
        distance=positive(trailing['distance_bps'],'Takip mesafesi')
        step=positive(trailing['min_step_bps'],'Takip güncelleme aralığı')
        if not 1<=distance<=5000 or not 1<=step<=distance:
            raise ValueError('Takip mesafesi 1–5000 bps, güncelleme aralığı 1–mesafe arasında olmalı.')
        if stop is None:
            raise ValueError('Takip eden stop için başlangıç stopu gerekli.')
        if direction*(activation-ref)<0 or targets and direction*(Decimal(targets[-1]['price'])-activation)<=0:
            raise ValueError('Takip etkinleşmesi referans ile son hedef arasında olmalı.')
    for key in ('allow_scale_in','allow_reverse','allow_reentry'):
        if type(management[key]) is not bool: raise ValueError('Yönetim izni boolean olmalı.')
    if management['allow_reverse']: raise ValueError('Otomatik yön çevirme desteklenmiyor.')
    be=management['break_even_after_target']
    if be is not None and (stop is None or type(be) is not int or not 1<=be<len(targets)):
        raise ValueError('Girişe stop hedefi geçersiz.')
    if type(plan['max_runs']) is not int or plan['max_runs']!=1:
        raise ValueError('Plan ilk etkinleştirmede tek başlangıç girişine yetkilidir.')
    if execution['strategy']=='GRID':
        if 'grid' not in plan: raise ValueError('Grid tanımı gerekli.')
        g=plan['grid'];exact_fields(g,'lower upper intervals spacing','Grid')
        lo,hi=positive(g['lower'],'Alt'),positive(g['upper'],'Üst')
        if not lo<=ref<hi or type(g['intervals']) is not int or not 2<=g['intervals']<=100:
            raise ValueError('Grid bandı veya sayısı geçersiz.')
        if g['spacing'] not in ('ARITHMETIC','GEOMETRIC'): raise ValueError('Grid aralık türü geçersiz.')
        if not management['allow_scale_in'] or not management['allow_reentry'] or be is not None:
            raise ValueError('Grid döngü yetkisi açık olmalı; otomatik girişe stop ayrı politikadır.')
    elif 'grid' in plan or management['allow_scale_in'] or management['allow_reentry']:
        raise ValueError('Tek giriş planında grid/artırma/yeniden giriş desteklenmiyor.')
    for field in ('analysis_ref','rationale'):
        if not isinstance(plan[field],str) or not 1<=len(plan[field])<=2000:
            raise ValueError('Plan gerekçesi ve analiz kaynağı gerekli.')
    return plan


def single_protection_levels(plan):
    if plan['stop'] is not None:
        yield 'STOP_MARKET', plan['stop']
    if plan['targets']:
        yield 'TAKE_PROFIT_MARKET', plan['targets'][-1]['price']
