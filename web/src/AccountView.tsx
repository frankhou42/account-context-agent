import { useState } from 'react'
import { post, useLoad, type Account, type Claim, type Evidence, type Update } from './api'
import { day, show } from './format'

interface Props {
  id: string
  by: string
  onChange: () => void
}

export function AccountView({ id, by, onChange }: Props) {
  const url = `/api/accounts/${encodeURIComponent(id)}`
  const { data: a, error, load } = useLoad<Account>(url, 5000)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')

  async function run(path: string, body: unknown) {
    setBusy(true)
    setProblem('')
    try {
      await post(path, body)
    } catch (e) {
      setProblem((e as Error).message)
    }
    await load()
    onChange()
    setBusy(false)
  }

  if (!a) return error ? <p role="alert">{error}</p> : <p>Loading…</p>
  const named = by.trim() !== ''
  return (
    <>
      <h2>{a.name}</h2>
      {(problem || error) && <p role="alert">{problem || error}</p>}

      <h3>Proposed CRM updates ({a.updates.length})</h3>
      {a.updates.length === 0 && <p className="quiet">Nothing waits for a decision.</p>}
      {a.updates.length > 0 && !named && (
        <p className="warning">Enter your name at the top to decide.</p>
      )}
      {a.updates.map((u) => (
        <UpdateCard
          key={u.id}
          update={u}
          account={a}
          disabled={busy || !named}
          onDecide={(decision, value) => void run(`/api/updates/${u.id}`, { decision, by, value })}
        />
      ))}

      <div className="heading">
        <h3>Brief</h3>
        <button disabled={busy} onClick={() => void run(`${url}/brief`, {})}>
          {busy ? 'Working…' : a.brief ? 'Write a new brief' : 'Write a brief'}
        </button>
      </div>
      {a.brief ? (
        <table>
          <thead>
            <tr>
              <th scope="col">Topic</th>
              <th scope="col">What the messages say</th>
              <th scope="col">In the CRM</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(a.labels).map(([field, label]) => (
              <tr key={field}>
                <th scope="row">{label}</th>
                <td>
                  <Said field={field} claim={a.brief!.claims[field]!} />
                </td>
                <td>{show(field, a.crm[field] ?? null)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p>No brief yet. Writing one takes two to three minutes with a local model.</p>
      )}

      <details>
        <summary>CRM changes ({a.audit.length})</summary>
        {a.audit.length === 0 && <p>None yet.</p>}
        <ul className="plain">
          {a.audit.map((x) => (
            <li key={x.id}>
              {a.labels[x.field]}: {show(x.field, x.old_value)} → {show(x.field, x.new_value)},
              approved by {x.actor}
            </li>
          ))}
        </ul>
      </details>
      <details>
        <summary>All messages ({a.messages.length})</summary>
        <ul className="plain">
          {a.messages.map((m) => (
            <li key={m.id}>
              <small className="quiet">
                {m.id}, {day(m.date)}, {m.source} by {m.author}
              </small>
              <p>{m.text}</p>
            </li>
          ))}
        </ul>
      </details>
    </>
  )
}

function Said({ field, claim }: { field: string; claim: Claim }) {
  if (claim.state === 'no evidence') return <span className="quiet">No message says.</span>
  if (claim.state === 'failed') return <span>The model failed here. Write a new brief.</span>
  if (claim.state === 'contradiction') {
    return (
      <>
        <strong>The messages contradict each other.</strong>
        {claim.evidence.map((e) => (
          <div key={e.message + e.value}>
            {show(field, e.value)}
            <Source evidence={e} />
          </div>
        ))}
      </>
    )
  }
  return (
    <>
      <strong>{show(field, claim.value)}</strong>
      {claim.earlier.length > 0 && (
        <span className="quiet">
          {' '}
          (before: {[...new Set(claim.earlier.map((e) => show(field, e.value)))].join(', ')})
        </span>
      )}
      <Source evidence={claim.evidence[0]!} />
    </>
  )
}

function Source({ evidence }: { evidence: Evidence }) {
  return (
    <span className="source">
      {evidence.message}, {day(evidence.date)}
      <q>{evidence.quote}</q>
    </span>
  )
}

interface CardProps {
  update: Update
  account: Account
  disabled: boolean
  onDecide: (decision: 'approve' | 'reject', value?: string) => void
}

function UpdateCard({ update: u, account, disabled, onDecide }: CardProps) {
  const [edit, setEdit] = useState<string | null>(null)
  const label = account.labels[u.field]!
  return (
    <section className="change" role="group" aria-label={`Update of ${label}`}>
      <h4>{label}</h4>
      <dl>
        <div>
          <dt>In the CRM</dt>
          <dd>{show(u.field, u.old_value)}</dd>
        </div>
        <div>
          <dt>From the messages</dt>
          <dd>
            <strong>{show(u.field, u.new_value)}</strong>
            <Source evidence={u.sources[0]!} />
          </dd>
        </div>
      </dl>
      {edit === null ? (
        <div className="actions">
          <button className="main" disabled={disabled} onClick={() => onDecide('approve')}>
            Write {show(u.field, u.new_value)}
          </button>
          <button disabled={disabled} onClick={() => setEdit(u.new_value)}>
            Edit
          </button>
          <button disabled={disabled} onClick={() => onDecide('reject')}>
            Reject
          </button>
        </div>
      ) : (
        <form
          className="actions"
          onSubmit={(e) => {
            e.preventDefault()
            onDecide('approve', edit)
          }}
        >
          <label>
            New value{' '}
            {u.field === 'forecast' ? (
              <select value={edit} onChange={(e) => setEdit(e.target.value)}>
                {account.forecasts.map((f) => (
                  <option key={f}>{f}</option>
                ))}
              </select>
            ) : (
              <input
                type={u.field === 'close_date' ? 'date' : 'text'}
                value={edit}
                maxLength={80}
                required
                onChange={(e) => setEdit(e.target.value)}
              />
            )}
          </label>
          <button className="main" disabled={disabled}>
            Write this value
          </button>
          <button type="button" onClick={() => setEdit(null)}>
            Cancel
          </button>
        </form>
      )}
    </section>
  )
}
