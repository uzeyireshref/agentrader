"""Small pairing screen served before loading the authenticated remote terminal."""
LOGIN_HTML = """<!doctype html>
<html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Agentrader · Demo beta</title>
<style>
:root{color-scheme:dark;font-family:system-ui,sans-serif;background:#10151d;color:#e8eef5}
body{margin:0;min-height:100vh;display:grid;place-items:center}
main{width:min(25rem,calc(100vw - 4rem));padding:2rem}
h1{font-size:1.7rem;margin-bottom:.5rem}p{line-height:1.6;color:#aebdcd}
label{display:block;margin:1.5rem 0 .5rem}input,button{box-sizing:border-box;width:100%;
padding:.8rem;font:inherit;border-radius:.4rem;border:1px solid #526477}
input{background:#18212c;color:#fff}button{margin-top:1rem;background:#bde1ff;color:#102236;
font-weight:600;cursor:pointer}button:disabled{opacity:.5}#error{color:#ffb7b7;min-height:1.6rem}
</style></head><body><main>
<p>AGENTRADER / MÜŞTERİ BETASI</p><h1>Demo çalışma alanına giriş</h1>
<p>Grafiği ve botu Binance demo hesabıyla test edin. İşlemler sanal bakiye kullanır.</p>
<form id="login"><label for="access">Davet erişim anahtarı</label>
<input id="access" type="password" autocomplete="current-password" required maxlength="256">
<button id="submit" type="submit">Çalışma alanını aç</button>
<p id="error" role="alert"></p></form></main>
<script>
const form=document.getElementById('login'),input=document.getElementById('access'),
button=document.getElementById('submit'),error=document.getElementById('error');
form.addEventListener('submit',async event=>{
 event.preventDefault();button.disabled=true;error.textContent='';
 let secret=input.value;input.value='';
 try{
  const intent=crypto.randomUUID().replaceAll('-','');
  document.cookie='agentrader_pair_intent='+intent+'; Path=/; SameSite=Strict; Max-Age=43260'+(location.protocol==='https:'?'; Secure':'');
  const response=await fetch('/api/session',{method:'POST',credentials:'same-origin',
   headers:{'X-Agentrader-Pair-Intent':intent,Authorization:'Bearer '+secret}});
  secret='';
  if(!response.ok){error.textContent=response.status===429?'Çok fazla deneme. Biraz bekleyip tekrar deneyin.':'Giriş doğrulanamadı. Erişim anahtarını kontrol edin.';return;}
  location.reload();
 }catch{error.textContent='Bağlantı kurulamadı. Tekrar deneyin.';}
 finally{secret='';button.disabled=false;input.focus();}
});
</script></body></html>"""
