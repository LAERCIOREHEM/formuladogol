// SC-R2 editorial delivery isolated from sports dispatch; explicit subscription-bound consent.
import { buildPushPayload } from '@block65/webcrypto-web-push';
export const EDITORIAL_VERSION = 1;
const SITE = 'https://formuladogol.com.br';
const PREFIX = 'sc-r2-2026-';
const TITLES = Object.freeze({
  [PREFIX+'r38']: 'Rodada 38 — os fatos decisivos',
  [PREFIX+'retrospectiva']: 'Retrospectiva do Brasileirão 2026',
  [PREFIX+'auditoria']: 'AF-Previsão 2026 — acertos, erros e aprendizados'
});
const HASH = /^[a-f0-9]{64}$/;
const START = Date.parse('2026-12-03T00:30:00Z');
const END = Date.parse('2026-12-08T00:00:00Z');
export function inWindow(now) { return now >= START && now < END; }
export function validateManifest(m) {
  if (m?.schema !== 1 || m.season !== 2026 || m.state !== 'OFFICIALLY_RECONCILED' ||
      !HASH.test(m.factual_revision || '') || !HASH.test(m.forecast_revision || '') ||
      !Number.isFinite(Date.parse(m.verified_at)) || Date.parse(m.verified_at) < START ||
      !Array.isArray(m.artigos) || m.artigos.length < 2 || m.artigos.length > 3) throw Error('editorial_manifest_invalid');
  const seen = new Set();
  for (const a of m.artigos) {
    const id = a.id_editorial;
    if (!Object.hasOwn(TITLES,id) || seen.has(id) || a.slug !== id+'.html' ||
        a.url !== SITE+'/analises/'+a.slug || !HASH.test(a.sha256 || '') || m.files?.[a.slug] !== a.sha256)
      throw Error('editorial_identity_invalid');
    seen.add(id);
  }
  if (!seen.has(PREFIX+'r38') || !seen.has(PREFIX+'retrospectiva') ||
      seen.has(PREFIX+'auditoria') !== (m.status?.scientific === 'CERTIFIED_COHORT')) throw Error('editorial_gate_invalid');
  return m.artigos.map(a=>({id:a.id_editorial,slug:a.slug,sha256:a.sha256,title:TITLES[a.id_editorial]}));
}
async function hash(bytes) { return [...new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))].map(b=>b.toString(16).padStart(2,'0')).join(''); }
async function readPublic(path,fetcher=fetch) {
  const url=SITE+'/analises/'+path;
  const res=await fetcher(url,{redirect:'error',headers:{'Cache-Control':'no-cache'},cf:{cacheTtl:0}});
  if(res.status!==200)return null;
  if(res.url && res.url!==url)throw Error('editorial_redirect');
  const bytes=await res.arrayBuffer();if(bytes.byteLength>4_000_000)throw Error('editorial_too_large');
  return bytes;
}
export async function getConsent(db,installationId,endpoint,auth) {
  const row=await db.prepare('SELECT s.subscription_id, COALESCE(e.enabled,0) AS enabled FROM push_subscriptions s LEFT JOIN sc_r2_editorial_preferences e ON e.subscription_id=s.subscription_id WHERE s.installation_id=? AND s.endpoint=? AND s.auth=? AND s.active=1').bind(installationId,endpoint,auth).first();
  return row ? {subscriptionId:row.subscription_id,enabled:Number(row.enabled)===1}:null;
}
export async function changeConsent(db,installationId,endpoint,auth,enabled) {
  if(typeof enabled!=='boolean')throw Error('editorial_explicit_boolean_required');
  const current=await getConsent(db,installationId,endpoint,auth);if(!current)return null;
  await db.prepare('INSERT INTO sc_r2_editorial_preferences(subscription_id,enabled,updated_at) VALUES(?,?,CURRENT_TIMESTAMP) ON CONFLICT(subscription_id) DO UPDATE SET enabled=excluded.enabled,updated_at=CASE WHEN enabled<>excluded.enabled THEN CURRENT_TIMESTAMP ELSE updated_at END').bind(current.subscriptionId,enabled?1:0).run();
  return {enabled};
}
export function payloadFor(id) {
  if(!Object.hasOwn(TITLES,id))throw Error('editorial_unknown');
  return {title:'Fórmula do Gol — análise publicada',body:TITLES[id],tag:'fdg-'+id,renotify:false,badgeIncrement:1,data:{type:'editorial_2026',eventKey:id,url:'/analises/'+id+'.html'}};
}
async function send(env,row,id) {
  const stub=env.PUSH_STATE.get(env.PUSH_STATE.idFromName('global'));
  const r=await stub.fetch('https://internal/vapid');if(!r.ok)throw Error('vapid_unavailable');
  const keys=await r.json();
  const request=await buildPushPayload({data:payloadFor(id),options:{ttl:3600,urgency:'normal'}},{endpoint:row.endpoint,expirationTime:row.expiration_time??null,keys:{p256dh:row.p256dh,auth:row.auth}},{subject:keys.subject,publicKey:keys.publicKey,privateKey:keys.privateKey});
  return fetch(row.endpoint,request);
}
export async function discover(env,fetcher=fetch) {
  const known=await env.DB.prepare('SELECT COUNT(*) AS n FROM sc_r2_editorial_articles').first();
  if(Number(known?.n)===3)return 0;
  const raw=await readPublic(PREFIX+'manifest.json',fetcher);if(!raw)return 0;
  const manifest=JSON.parse(new TextDecoder().decode(raw));const articles=validateManifest(manifest);
  let added=0;
  for(const a of articles){
    const existing=await env.DB.prepare('SELECT id FROM sc_r2_editorial_articles WHERE id=?').bind(a.id).first();if(existing)continue;
    const bytes=await readPublic(a.slug,fetcher);if(!bytes||await hash(bytes)!==a.sha256)continue;
    const html=new TextDecoder().decode(bytes);
    if(!html.includes('data-fdg-editorial-id="'+a.id+'"')||!html.includes('data-sc-r2-factual-revision="'+manifest.factual_revision+'"'))continue;
    const result=await env.DB.prepare('INSERT OR IGNORE INTO sc_r2_editorial_articles(id,sha256,factual_revision) VALUES(?,?,?)').bind(a.id,a.sha256,manifest.factual_revision).run();
    added+=Number(result?.meta?.changes||0);
  }
  return added;
}
export async function deliverPending(env,sender=send) {
  // Per installation, not endpoint: rotations never repeat an editorial.
  // Consent after discovery does not trigger historical notifications.
  const query=`SELECT a.id,s.subscription_id,s.installation_id,s.endpoint,s.auth,s.p256dh,s.expiration_time
  FROM sc_r2_editorial_articles a
  JOIN sc_r2_editorial_preferences p ON p.enabled=1 AND p.updated_at<=a.discovered_at
  JOIN push_subscriptions s ON s.subscription_id=p.subscription_id AND s.active=1
  WHERE NOT EXISTS (SELECT 1 FROM sc_r2_editorial_deliveries d WHERE d.article_id=a.id AND d.installation_id=s.installation_id)
  AND NOT EXISTS (SELECT 1 FROM push_subscriptions newer WHERE newer.installation_id=s.installation_id AND newer.active=1 AND (newer.updated_at>s.updated_at OR (newer.updated_at=s.updated_at AND newer.subscription_id>s.subscription_id)))
  ORDER BY a.discovered_at,a.id,s.subscription_id LIMIT 10`;
  const rows=(await env.DB.prepare(query).all()).results||[];
  let sent=0;
  for(const r of rows){
    // Atomic claim also rechecks live opt-in. Claimed is terminal for automatic retries:
    // ambiguous push acceptance must not be sent again.
    const lock=await env.DB.prepare(`INSERT OR IGNORE INTO sc_r2_editorial_deliveries(article_id,installation_id,subscription_id,status)
    SELECT a.id,s.installation_id,s.subscription_id,'claimed' FROM sc_r2_editorial_articles a
    JOIN push_subscriptions s ON s.subscription_id=? AND s.installation_id=? AND s.active=1
    JOIN sc_r2_editorial_preferences p ON p.subscription_id=s.subscription_id AND p.enabled=1 AND p.updated_at<=a.discovered_at
    WHERE a.id=?`).bind(r.subscription_id,r.installation_id,r.id).run();
    if(Number(lock?.meta?.changes)!==1)continue;
    let status='uncertain';
    try {
      const current=await getConsent(env.DB,r.installation_id,r.endpoint,r.auth);
      if(!current?.enabled)status='revoked';
      else {const response=await sender(env,r,r.id);status=response.ok?'accepted':'rejected';if(response.ok)sent++;}
    } catch (_) { /* No retry after an ambiguous attempt. */ }
    await env.DB.prepare('UPDATE sc_r2_editorial_deliveries SET status=?,updated_at=CURRENT_TIMESTAMP WHERE article_id=? AND installation_id=? AND status=\'claimed\'').bind(status,r.id,r.installation_id).run();
  }
  return sent;
}
export async function runEditorial(env,now=Date.now()) {
  if(!inWindow(now))return {state:'outside_window'};
  await discover(env);return {state:'checked',accepted:await deliverPending(env)};
}
export async function editorialStatus(env) {
  const a=await env.DB.prepare('SELECT COUNT(*) AS n FROM sc_r2_editorial_articles').first();
  const p=await env.DB.prepare('SELECT COUNT(*) AS n FROM sc_r2_editorial_preferences WHERE enabled=1').first();
  const d=await env.DB.prepare('SELECT status,COUNT(*) AS n FROM sc_r2_editorial_deliveries GROUP BY status').all();
  return {ok:true,version:EDITORIAL_VERSION,window:inWindow(Date.now())?'open':'closed',articles:Number(a?.n||0),optIns:Number(p?.n||0),deliveries:d.results||[]};
}
