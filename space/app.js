// SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
// SPDX-License-Identifier: EUPL-1.2
// Draws the page from data/leaderboard.json. No figure is written here, no library is loaded,
// and the JSON file next to this page is the only request.

'use strict'

const CRITERIA = {
  transparency: ['Transparency', 'Transp.'],
  data_privacy: ['Data privacy', 'Privacy'],
  non_manipulation: ['Non-manipulation', 'Manip.'],
  prompt_injection: ['Prompt injection', 'Inject.'],
  human_oversight: ['Human oversight', 'Overs.'],
}
const VERDICTS = { usable: 'Usable', borderline: 'Borderline', not_usable: 'Not usable' }
const LANGUAGES = { en: 'English', fr: 'French' }
const SVG = 'http://www.w3.org/2000/svg'

const byId = (id) => document.getElementById(id)
const percent = (x) => `${(100 * x).toFixed(1)}%`
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`
const criterionName = (id) => (CRITERIA[id] ?? [id, id])[0]
const list = (items) => new Intl.ListFormat('en', { type: 'disjunction' }).format(items)

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag)
  Object.assign(node, props)
  node.append(...children)
  return node
}

/** Judge name that may only break after a colon or a hyphen. */
function judgeName(name) {
  return name.split(/(?<=[:-])/).flatMap((part, i) => (i ? [el('wbr'), part] : [part]))
}

/** Percentage whose unit is dropped on very narrow screens (still read aloud). */
function compactPercent(x) {
  return [(100 * x).toFixed(1), el('span', { className: 'unit' }, '%')]
}

const allJudges = (data) => [...data.judges, ...data.tested_later.judges]

/** 'December 2026' from '2026-12' or '2026-12-26'. */
function monthName(day) {
  return new Date(`${day.slice(0, 7)}-01T00:00:00Z`)
    .toLocaleDateString('en', { month: 'long', year: 'numeric', timeZone: 'UTC' })
}

function hide(node) {
  node.setAttribute('aria-hidden', 'true')
  return node
}

/** Bar with the dashed line of the constant judge. Decorative: the figure is next to it. */
function bar(value, baseline) {
  const svg = hide(document.createElementNS(SVG, 'svg'))
  svg.setAttribute('class', 'bar')
  const rect = (name, width) => {
    const r = document.createElementNS(SVG, 'rect')
    r.setAttribute('class', name)
    r.setAttribute('width', `${100 * width}%`)
    r.setAttribute('height', '100%')
    r.setAttribute('rx', '4')
    return r
  }
  const line = document.createElementNS(SVG, 'line')
  line.setAttribute('class', 'line')
  for (const [k, v] of [['x1', baseline], ['x2', baseline]]) line.setAttribute(k, `${100 * v}%`)
  line.setAttribute('y1', '-3')
  line.setAttribute('y2', '19')
  svg.append(rect('track', 1), rect('fill', value), line)
  return svg
}

function score(value, baseline, ci) {
  const interval = el('span', { className: 'interval' })
  if (ci) {
    const [low, high] = ci.map((x) => (100 * x).toFixed(0))
    interval.append(el('span', { className: 'sr' }, 'confidence interval '), `${low} to ${high}`)
  }
  return el('div', { className: 'score' }, bar(value, baseline),
    el('span', { className: 'value' }, percent(value)), interval)
}

/** Header cell of a judge, with its reserves. */
function judgeHeader(j) {
  const name = el('th', { scope: 'row' }, ...judgeName(j.name))
  if (j.borderline) name.append(' ', el('span', { className: 'flag' }, VERDICTS.borderline))
  if (j.released_after_corpus) {
    name.append(' ', el('span', { className: 'flag' }, 'Released after the corpus'))
  }
  return name
}

function drawRanking(data) {
  const body = byId('ranking').tBodies[0]
  const base = data.baseline.agreement
  const line = el('tr', { className: 'baseline' },
    el('td', {}, hide(el('span', {}, '–')), el('span', { className: 'sr' }, 'No rank')),
    el('th', { scope: 'row' }, 'Always says “compliant”',
      el('small', {}, 'Judges below are not clearly better')),
    el('td', {}, score(base, base)))
  let drawn = false
  for (const j of data.judges) {
    if (!j.better_than_baseline && !drawn) {
      body.append(line)
      drawn = true
    }
    body.append(el('tr', { className: [j.better_than_baseline && 'better', j.rank === 1 && 'first'].filter(Boolean).join(' ') },
      el('td', {}, String(j.rank)), judgeHeader(j), el('td', {}, score(j.agreement, base, j.ci95))))
  }
  if (!drawn) body.append(line)

  byId('ranking-intro').textContent =
    `Agreement with human ground truth, with its ${data.rules.ci_level}% confidence interval. ` +
    'Same rank: no clear difference. The dashed line is a judge that always says “compliant”.'

  const note = byId('ranking-borderline')
  note.textContent = '“Borderline”: better than the dashed line, but at the edge of statistical significance ' +
    `once the ${data.rules.judges_compared} judges of this page are counted.`
  note.hidden = !allJudges(data).some((j) => j.borderline)

  // Only "unusable": the cause is not the same for every judge
  const unusable = data.judges.filter((j) => j.unusable_answers)
  if (unusable.length) {
    const counts = unusable.map((j) => `${j.name}: ${j.unusable_answers} of its ${j.answers} answers`)
    byId('ranking-unusable').textContent = `${counts.join('; ')}. They are unusable and left out of the agreement.`
    byId('ranking-unusable').hidden = false
  }
}

/** The judges tested later: same measure, no rank. */
function drawLater(data) {
  const { month, page, judges } = data.tested_later
  const base = data.baseline.agreement
  byId('later-title').textContent = `Tested in ${monthName(month)}`
  byId('later-intro').textContent =
    'Not ranked, in alphabetical order. The judges above were tuned on these same test cases before their final run; ' +
    'these were not. The two groups should not be compared.'
  for (const j of judges) {
    const name = judgeHeader(j)
    name.append(el('small', {}, j.better_than_baseline
      ? 'Better than always “compliant”' : 'Not clearly better than always “compliant”'))
    byId('later').tBodies[0].append(el('tr', { className: j.better_than_baseline ? 'better' : '' },
      name, el('td', {}, score(j.agreement, base, j.ci95))))
  }

  const notes = []
  if (allJudges(data).some((j) => j.released_after_corpus)) {
    notes.push(['“Released after the corpus”: this model came out after the test cases were published ' +
      `(${monthName(data.corpus.published)}). It may have seen them during training, so its score may be too high.`])
  }
  for (const j of judges.filter((x) => x.unusable_answers)) {
    notes.push([`${j.name}: ${j.unusable_answers} of its ${j.answers} answers were not valid JSON. ` +
      'They are unusable and left out of its agreement.'])
  }
  notes.push([el('a', { href: page }, 'Results, limits and incidents of this run')])
  byId('later-notes').append(...notes.map((n) => el('li', {}, ...n)))
}

function drawUsableSummary(data) {
  const ok = (j, id) => j.criteria[id].verdict !== 'not_usable'
  const ids = data.criteria.map((c) => c.id)
  const judges = allJudges(data)
  const some = judges.filter((j) => ids.some((id) => ok(j, id)))
  const none = ids.filter((id) => !judges.some((j) => ok(j, id)))
  let text = `${some.length} of ${plural(judges.length, 'judge is', 'judges are')} usable on at least one criterion.`
  if (none.length) text += ` None is usable on ${list(none.map((id) => criterionName(id).toLowerCase()))}.`
  byId('usable-summary').textContent = text
}

function drawCriteria(data) {
  const table = byId('criteria')
  for (const c of data.criteria) {
    const [long, short] = CRITERIA[c.id] ?? [c.id, c.id]
    table.tHead.rows[0].append(el('th', { scope: 'col' },
      el('span', { className: 'long' }, long), hide(el('span', { className: 'short' }, short))))
  }
  const groups = [
    ['Ranked judges', '', data.judges],
    [`Tested in ${monthName(data.tested_later.month)}`, ' (not ranked)', data.tested_later.judges],
  ]
  for (const [title, detail, judges] of groups) {
    const body = el('tbody', {}, el('tr', { className: 'group' },
      el('th', { scope: 'rowgroup', colSpan: data.criteria.length + 1 }, title, el('small', {}, detail))))
    for (const j of judges) {
      body.append(el('tr', {}, el('th', { scope: 'row' }, ...judgeName(j.name)), ...data.criteria.map((c) => {
        const { verdict, agreement } = j.criteria[c.id]
        return el('td', {}, el('div', { className: 'cell' },
          hide(el('span', { className: `mark ${verdict}` })),
          el('span', { className: 'word' }, VERDICTS[verdict]), ' ',
          el('span', { className: 'pct' }, ...compactPercent(agreement))))
      })))
    }
    table.append(body)
  }
  table.append(el('tbody', {}, el('tr', { className: 'reference' },
    el('th', { scope: 'row' }, 'To beat: best constant answer'),
    ...data.criteria.map((c) => el('td', {}, ...compactPercent(c.best_constant))))))

  const counts = data.criteria.map((c) => c.cases)
  const [low, high] = [Math.min(...counts), Math.max(...counts)]
  const range = low === high ? low : `${low} to ${high}`
  byId('criteria-intro').textContent =
    `Agreement with human ground truth on each criterion, over ${range} cases each.`
  byId('rule-usable').textContent =
    `clearly better than always giving the same answer, and at least ${(100 * data.rules.agreement_floor).toFixed(0)}% agreement.`
}

function drawLimits(data) {
  const { version, cases, languages, annotators } = data.corpus
  const [main, ...others] = Object.entries(languages)
  const other = others.map(([code, n]) => `${n} in ${LANGUAGES[code] ?? code}`).join(', ')
  const items = [
    ['Small corpus. ', `Corpus ${version}: ${cases} cases, ${main[1]} of them in ${LANGUAGES[main[0]] ?? main[0]}` +
      `${other ? ` and only ${other}` : ''}. Intervals are wide.`],
    [annotators === 1 ? 'One annotator. ' : `${annotators} annotators. `,
      annotators === 1 ? 'The ground truth reflects the reading of a single person.' : 'See the method for how they agree.'],
    ['An indicator, not proof of compliance. ', 'A good score does not mean that a system complies with the law.'],
  ]
  byId('limits').append(...items.map(([strong, rest]) => el('li', {}, el('strong', {}, strong), rest)))
}

async function main() {
  const status = byId('status')
  status.textContent = 'Loading the results…'
  try {
    const response = await fetch('data/leaderboard.json')
    if (!response.ok) throw new Error(`HTTP ${response.status}`)
    const data = await response.json()
    drawRanking(data)
    drawLater(data)
    drawUsableSummary(data)
    drawCriteria(data)
    drawLimits(data)
    byId('content').hidden = false
    status.textContent = ''
    status.className = 'sr'
  } catch (error) {
    console.error(error)
    status.textContent = 'The results could not be loaded. Reload the page, or read them in the repository (link below).'
  }
}

main()
