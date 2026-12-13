import importlib.util
import json
from pathlib import Path
from unittest.mock import MagicMock
import pytest

SOURCE = Path(__file__).resolve().parents[1]/'services/app.py'

def load(monkeypatch, tmp_path, role):
    monkeypatch.setenv('SERVICE_ROLE', role)
    monkeypatch.setenv('DD_SERVICE', role)
    fault_file = tmp_path/'faults.json'
    fault_file.write_text('{}')
    monkeypatch.setenv('FAULT_FILE',str(fault_file))
    spec = importlib.util.spec_from_file_location('app_'+role,SOURCE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, module.app.test_client(), fault_file

@pytest.mark.parametrize('role',['frontend','gateway','user','order','payment'])
def test_health_does_not_depend_on_db(monkeypatch,tmp_path,role):
    m,c,_ = load(monkeypatch,tmp_path,role)
    monkeypatch.setattr(m,'connect',lambda: (_ for _ in ()).throw(RuntimeError('db down')))
    assert c.get('/healthz').status_code == 200
    assert c.get('/readyz').status_code == (500 if role in ('user','order') else 200)

def test_frontend_validation_and_checkout(monkeypatch,tmp_path):
    m,c,_ = load(monkeypatch,tmp_path,'frontend')
    for value in (99,'1',True,-1):
        assert c.post('/checkout',json={'user_id':value}).status_code == 400
    called = MagicMock(return_value={'order_id':'abc','status':'authorized'})
    monkeypatch.setattr(m,'call',called)
    assert c.post('/checkout',json={'user_id':2}).status_code == 201
    assert called.call_args.args[0:2] == ('gateway','/api/checkout')

def test_gateway_dependency_sequence(monkeypatch,tmp_path):
    m,c,_ = load(monkeypatch,tmp_path,'gateway')
    called=MagicMock(side_effect=[{'id':1},{'status':'authorized'}])
    monkeypatch.setattr(m,'call',called)
    assert c.post('/api/checkout',json={'user_id':1}).status_code == 201
    assert [x.args[0] for x in called.call_args_list] == ['user','order']

def test_payment_error_fault_and_reset(monkeypatch,tmp_path):
    m,c,f = load(monkeypatch,tmp_path,'payment')
    f.write_text(json.dumps({'payment':{'error_rate':1}}))
    assert c.post('/payments',json={}).status_code == 500
    assert c.get('/healthz').status_code == 200
    f.write_text('{}')
    assert c.post('/payments',json={}).json['status'] == 'authorized'

def test_dependency_timeout_is_controlled(monkeypatch,tmp_path):
    m,c,_ = load(monkeypatch,tmp_path,'frontend')
    monkeypatch.setattr(m.requests,'request',MagicMock(side_effect=m.requests.Timeout()))
    result=c.post('/checkout',json={'user_id':1})
    assert result.status_code == 503
    assert result.json['dependency'] == 'gateway'

def test_order_does_not_persist_failed_payment(monkeypatch,tmp_path):
    m,c,_ = load(monkeypatch,tmp_path,'order')
    monkeypatch.setattr(m,'call',MagicMock(side_effect=m.UpstreamError('payment',502)))
    db=MagicMock()
    monkeypatch.setattr(m,'connect',db)
    assert c.post('/orders',json={'user_id':1}).status_code == 502
    db.assert_not_called()

def test_user_query_is_parameterized(monkeypatch,tmp_path):
    m,c,_ = load(monkeypatch,tmp_path,'user')
    db=MagicMock()
    conn=db.return_value.__enter__.return_value
    conn.execute.return_value.fetchone.return_value=(2,'premium')
    monkeypatch.setattr(m,'connect',db)
    assert c.get('/users/2').json == {'id':2,'tier':'premium'}
    assert conn.execute.call_args.args[1] == (2,)
