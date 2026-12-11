from fastapi.testclient import TestClient
import main

def test_flow(tmp_path,monkeypatch):
    shared=tmp_path/'shared'; received=tmp_path/'received'; shared.mkdir(); received.mkdir()
    monkeypatch.setattr(main,'HISTORY_DB',tmp_path/'history.sqlite3'); monkeypatch.setattr(main,'SHARED',shared); monkeypatch.setattr(main,'RECEIVED',received)
    monkeypatch.setattr(main,'loopback',lambda r:True)
    phone=TestClient(main.app); laptop=TestClient(main.app)
    assert phone.get('/files').status_code==401
    assert phone.post('/login',json={'pin':main.PIN}).status_code==200
    assert phone.post('/share?filename=a.txt',content=b'x').status_code==403
    assert phone.post('/upload?filename=a.txt',content=b'abc').status_code==200
    assert phone.post('/upload?filename=a.txt',content=b'def').json()['name']=='a (1).txt'
    assert (received/'a.txt').read_bytes()==b'abc'
    assert phone.post('/upload?filename=../evil',content=b'x').status_code==400
    assert laptop.get('/bootstrap',params={'key':main.OWNER}).status_code==200
    assert laptop.get('/status').json()['owner']
    assert laptop.post('/share?filename=video.bin',content=b'012345').status_code==200
    assert phone.get('/download/video.bin').content==b'012345'
    assert laptop.get('/qr').status_code==404
    assert phone.post('/clipboard',json={'text':'hello'}).status_code==200
    assert laptop.get('/clipboard').json()['text']=='hello'
    assert phone.get('/received').status_code==403
    assert phone.post('/upload?filename=x',content=b'x',headers={'origin':'http://evil.test'}).status_code==403

    assert len(laptop.get('/history').json())==4
    assert len(phone.get('/history').json())==3
    assert TestClient(main.app).get('/history').status_code==401
