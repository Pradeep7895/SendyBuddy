// Optional browser verification: needs Playwright and Chrome, uses synthetic APIs only.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const http = require('node:http');
const fs = require('node:fs/promises');
const path = require('node:path');

(async () => {
  const root = path.resolve('frontend/dist');
  const server = http.createServer(async (req, res) => {
    const pathname = decodeURIComponent(new URL(req.url, 'http://localhost').pathname);
    const file = path.resolve(root, '.' + (pathname === '/' ? '/index.html' : pathname));
    if (!file.startsWith(root + path.sep)) { res.writeHead(403); return res.end(); }
    try {
      const data = await fs.readFile(file);
      res.setHeader('Content-Type', file.endsWith('.js') ? 'text/javascript' : file.endsWith('.css') ? 'text/css' : 'text/html');
      res.end(data);
    } catch { res.writeHead(404); res.end(); }
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const origin = `http://127.0.0.1:${server.address().port}`;
  let browser;
  try {
    browser = await chromium.launch({channel:'chrome', headless:true});
    const context = await browser.newContext();
    const page = await context.newPage();
    const errors=[];
    page.on('pageerror', error => errors.push(error.message));
    const record = (id, subject, folder, local=false) => ({id,subject,folder,sender:'synthetic@example.com',
      body:'Synthetic browser test',preview:'Synthetic browser test',date:new Date().toISOString(),
      ...(local ? {db_id:1,can_delete_local:true} : {})});
    const inbox=[record('a','First synthetic message','inbox'),record('b','Second synthetic message','inbox')];
    const trash=[record('db-1','Local synthetic copy','trash',true),record('remote','Remote synthetic message','trash')];
    const calls=[];
    let release;
    const waiting = new Promise(resolve => { release=resolve; });
    await page.route('**/*', async route => {
      const url = new URL(route.request().url());
      if (url.origin !== origin) return route.abort();
      if (!url.pathname.startsWith('/api/') && !url.pathname.startsWith('/auth/')) return route.continue();
      let result={};
      if (url.pathname === '/auth/status') result={authenticated:true};
      else if (url.pathname === '/auth/profile') result={authenticated:true,email:'synthetic@example.com',name:'Synthetic Owner',csrf_token:'browser-fixture',session_marker:'fixture-session',session_expires_in:3600};
      else if (url.pathname === '/api/tasks') result={tasks:[],count:0};
      else if (url.pathname === '/api/scheduled-meetings') result={meetings:[]};
      else if (url.pathname === '/api/folder-counts') result={counts:{inbox:inbox.length,trash:trash.length}};
      else if (url.pathname === '/api/emails') result={emails:url.searchParams.get('folder')==='trash'?trash:inbox};
      else if (url.pathname === '/api/emails/trash') {
        const ids=route.request().postDataJSON().email_ids;
        calls.push(ids);
        if (calls.length === 1) await waiting;
        const confirmed=calls.length === 1 ? ['a'] : ids;
        for (const id of confirmed) { const index=inbox.findIndex(item=>item.id===id); if (index>=0) inbox.splice(index,1); }
        result={outcomes:ids.map(email_id=>({email_id,status:confirmed.includes(email_id)?'confirmed':'unconfirmed',
          retryable:!confirmed.includes(email_id),message:'Synthetic delayed response',folders:['trash']}))};
      } else if (url.pathname === '/api/emails/restore') {
        const ids=route.request().postDataJSON().email_ids;
        assert.equal(route.request().postDataJSON().target_folder,'original');
        result={outcomes:ids.map(email_id=>({email_id,status:'confirmed',retryable:false,folders:['sent']}))};
        trash.splice(0,trash.length);
      } else if (url.pathname.startsWith('/api/emails/')) {
        result={email:[...inbox,...trash].find(item=>item.id===url.pathname.split('/').at(-1))};
      }
      return route.fulfill({contentType:'application/json',body:JSON.stringify(result)});
    });
    await page.goto(origin);
    await page.getByText('First synthetic message',{exact:true}).waitFor();
    await page.locator('.gmail-toolbar input[type=checkbox]').check();
    await page.getByRole('button',{name:/Move to Trash \(2\)/}).click();
    assert.equal(await page.getByText('First synthetic message',{exact:true}).count(),1);
    assert.equal(await page.getByText('Second synthetic message',{exact:true}).count(),1);
    release();
    await page.getByText('1 confirmed; 1 unconfirmed or rejected.',{exact:false}).waitFor();
    assert.equal(await page.getByText('First synthetic message',{exact:true}).count(),0);
    assert.equal(await page.getByText('Second synthetic message',{exact:true}).count(),1);
    await page.getByRole('button',{name:'Retry unconfirmed items only'}).click();
    await page.getByText('1 confirmed; 0 unconfirmed or rejected.',{exact:false}).waitFor();
    assert.deepEqual(calls,[['a','b'],['b']]);
    await page.locator('.sidebar-nav button').filter({hasText:'Trash'}).click();
    await page.getByText('Local synthetic copy',{exact:true}).waitFor();
    await page.locator('.gmail-toolbar input[type=checkbox]').check();
    assert.equal(await page.getByRole('button',{name:/Delete local copies/}).count(),0);
    assert.equal(await page.getByRole('link',{name:'Open Gmail Trash'}).count(),1);
    await page.getByRole('button',{name:/Restore \(2\)/}).click();
    await page.getByText('Restored locations: sent.',{exact:false}).waitFor();
    assert.equal(await page.getByText('Remote synthetic message',{exact:true}).count(),0);
    assert.deepEqual(errors,[]);
    if (process.env.SB_BROWSER_SCREENSHOT) await page.screenshot({path:process.env.SB_BROWSER_SCREENSHOT,fullPage:true});
    console.log(JSON.stringify({browser:'Chrome',tests:['no optimistic removal','partial outcomes','retry only failed item','mixed selection deletion controls','actual restore location'],status:'passed'}));
  } finally {
    if (browser) await browser.close();
    await new Promise(resolve => server.close(resolve));
  }
})().catch(error => { console.error(error); process.exitCode=1; });
