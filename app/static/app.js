const $ = (id) => document.getElementById(id);
// 모델이 쓴 글은 textContent로만 넣는다. HTML로 해석하지 않는다
const el = (tag, cls, text) => Object.assign(document.createElement(tag), { className: cls || '', textContent: text || '' });
const EXAMPLE = '비전공 대학생 대상 RAG 입문, 2시간, 실습 포함';
let state = null;

function add(event) {
  const log = $('log');
  if (event.type === 'step') {
    let list = log.lastElementChild;
    if (!list || !list.classList.contains('steps')) log.append(list = el('ol', 'steps'));
    const li = el('li');
    li.append(el('b', '', event.name), el('span', '', event.note));
    list.append(li);
  } else {
    log.append(el('p', event.type, event.text));
  }
  log.scrollTop = log.scrollHeight;
}

function working(on) {
  $('working')?.remove();
  if (on) { const p = el('p', 'working', '강의안을 짜고 있습니다'); p.id = 'working'; $('log').append(p); $('log').scrollTop = 1e9; }
  for (const id of ['send', 'fresh', 'ok', 'revise', 'logout']) $(id).disabled = on;
  if (!on) $('ok').disabled = Boolean(state?.saved);
}

function empty() {
  const cover = el('header', 'cover');
  cover.append(el('h1', '', '어떤 수업을 준비하시나요?'), el('p', 'goal', '대상, 주제, 시간을 적으면 시간표와 실습 순서, 확인 문제까지 짜 드립니다.'));
  const box = el('div', 'body');
  const button = el('button', 'ghost', EXAMPLE);
  button.type = 'button';
  button.onclick = () => { $('msg').value = EXAMPLE; $('msg').focus(); };
  box.append(el('h2', '', '이렇게 적어 보세요'), button);
  $('plan').replaceChildren(cover, box);
  $('approve').hidden = true;
}

function draw(lesson) {
  const cover = el('header', 'cover');
  cover.append(el('h1', '', lesson.title), el('p', 'meta', `${lesson.audience}, ${lesson.total_minutes}분`), el('p', 'goal', lesson.goal));
  const time = el('ol', 'time');
  let at = 0;
  for (const part of lesson.parts) {
    const li = el('li');
    li.style.setProperty('--min', part.minutes);
    const block = el('div', `block ${part.kind}${part.minutes >= 30 ? ' long' : ''}`);
    block.append(el('b', '', String(part.minutes)), el('span', '', `분 ${part.kind}`));
    const what = el('div', 'what');
    what.append(el('b', '', part.title), el('span', '', part.how));
    if (part.steps.length) {
      const list = el('ol');
      part.steps.forEach((s) => list.append(el('li', '', s)));
      what.append(list);
    }
    li.append(el('span', 'at', String(at)), block, what);
    time.append(li);
    at += part.minutes;
  }
  const end = el('li', 'end');
  end.append(el('span', 'at', String(at)));
  time.append(end);

  const body = el('div', 'body');
  const quiz = el('ol', 'quiz');
  for (const q of lesson.quiz) {
    const li = el('li', '', q.question);
    const more = el('details');
    more.append(el('summary', '', '답 보기'), el('p', '', q.answer));
    li.append(more);
    quiz.append(li);
  }
  body.append(el('h2', '', '확인 문제'), quiz, el('h2', '', '참고 자료'),
    el('p', '', lesson.sources.join(', ') || '자료 폴더에서 참고한 문서가 없습니다. 내용은 AI가 쓴 것이니 수업 전에 확인해 주세요.'));
  $('plan').replaceChildren(cover, time, body);
  $('plan').scrollTop = 0;
}

function show(next) {
  state = next;
  $('log').replaceChildren();
  state.log.forEach(add);
  if (!state.lesson) return empty();
  draw(state.lesson);
  $('approve').hidden = false;
  $('asktext').textContent = state.saved ? '강의안을 저장했습니다' : '이 강의안을 파일로 저장할까요?';
  $('file').textContent = `결과/${state.saved || state.file}`;
  $('ok').textContent = state.saved ? '저장됨' : '저장 승인';
  $('ok').disabled = Boolean(state.saved);
}

async function reason(response) {
  const body = await response.json().catch(() => ({}));
  return typeof body.detail === 'string' ? body.detail : '요청을 처리하지 못했습니다.';
}

async function send(text) {
  add({ type: 'me', text });
  working(true);
  let finished = false;
  try {
    const response = await fetch('/api/chat', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: state?.session_id ?? null, message: text }),
    });
    if (!response.ok) throw new Error(await reason(response));
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let rest = '';
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      const lines = (rest + value).split('\n');
      rest = lines.pop();
      for (const line of lines) {
        const event = JSON.parse(line);
        $('working')?.remove();
        if (event.type === 'done') { finished = true; show(event); }
        else if (event.type === 'error') throw new Error(event.text);
        else { add(event); working(true); }
      }
    }
    if (!finished) throw new Error('연결이 끊겼습니다. 다시 보내 주세요.');
  } catch (error) {
    $('working')?.remove();
    add({ type: 'fail', text: error instanceof TypeError ? '서버에 연결하지 못했습니다. 서버가 켜져 있는지 확인해 주세요.' : error.message });
    $('msg').value = text;
  } finally {
    working(false);
  }
}

$('ask').onsubmit = (e) => {
  e.preventDefault();
  const text = $('msg').value.trim();
  if (!text || $('send').disabled) return;
  $('msg').value = '';
  send(text);
};
$('msg').onkeydown = (e) => {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); $('ask').requestSubmit(); }
};
$('revise').onclick = () => $('msg').focus();
$('fresh').onclick = () => { state = null; $('log').replaceChildren(); empty(); $('msg').focus(); };
$('ok').onclick = async () => {
  $('ok').disabled = true;
  try {
    const response = await fetch('/api/approve', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: state.session_id, revision: state.revision }),
    });
    if (!response.ok) throw new Error(await reason(response));
    show(await response.json());
  } catch (error) {
    add({ type: 'fail', text: error instanceof TypeError ? '서버에 연결하지 못해 저장하지 못했습니다.' : error.message });
    $('ok').disabled = false;
  }
};

empty();
$('logout').onclick = async () => {
  const response = await fetch('/logout', { method: 'POST' }).catch(() => null);
  if (response?.ok) location.replace('/');
  else add({ type: 'fail', text: '로그아웃하지 못했습니다. 서버가 켜져 있는지 확인해 주세요.' });
};
// 누구로 로그인했는지 보이고 마지막 대화를 이어서 연다
fetch('/api/me').then(async (r) => {
  if (!r.ok) return location.replace('/');
  const me = await r.json();
  $('who').textContent = me.name;
  $('who').title = me.email;
  if (me.session && !state && !$('log').children.length) show(me.session);
}).catch(() => {});
