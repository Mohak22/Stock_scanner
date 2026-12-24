
import { useCallback, useEffect, useRef, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { API_BASE_URL } from '../api/config'
import {
  useAgentRunProgress,
  useAutoCampaignProgress,
} from '../hooks/useResearchProgress'
import './AIResearchAssistant.css'

async function api(path, options = {}) {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...(options.headers || {})
    }
  })

  const data = await response.json().catch(() => ({}))

  if (!response.ok) {
    const detail = data.detail
    const message =
      typeof detail === 'string'
        ? detail
        : detail?.message ||
        JSON.stringify(detail || `Request failed (${response.status})`)

    const error = new Error(message)
    error.code = detail?.code || 'REQUEST_FAILED'
    error.status = response.status
    throw error
  }

  return data
}

async function streamChat(path, payload, onEvent) {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'text/event-stream'
    },
    body: JSON.stringify(payload)
  })

  if (!response.ok) {
    const data = await response.json().catch(() => ({}))
    throw new Error(
      data.detail?.message ||
      data.detail ||
      `Request failed (${response.status})`
    )
  }

  if (!response.body) {
    throw new Error('Streaming response is not supported by this browser.')
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  while (true) {
    const { value, done } = await reader.read()

    if (done) break

    buffer += decoder.decode(value, { stream: true })

    const blocks = buffer.split('\n\n')
    buffer = blocks.pop() || ''

    for (const block of blocks) {
      const lines = block.split('\n')
      let eventName = 'message'
      let data = ''

      for (const line of lines) {
        if (line.startsWith('event:')) {
          eventName = line.slice(6).trim()
        } else if (line.startsWith('data:')) {
          data += line.slice(5).trim()
        }
      }

      if (!data) continue

      let parsed

      try {
        parsed = JSON.parse(data)
      } catch {
        continue
      }

      onEvent(eventName, parsed)
    }
  }
}

function formatDate(value) {
  if (!value) return ''

  const date = new Date(value)

  return Number.isNaN(date.getTime())
    ? ''
    : date.toLocaleDateString()
}

function MarkdownMessage({ content }) {
  return (
    <div className="ai-chat-markdown">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          a: ({ ...props }) => (
            <a {...props} target="_blank" rel="noreferrer" />
          ),
          code: ({ className, children, ...props }) => {
            const isBlock = Boolean(className)

            return isBlock ? (
              <code className={className} {...props}>
                {children}
              </code>
            ) : (
              <code className="ai-inline-code" {...props}>
                {children}
              </code>
            )
          },
          pre: ({ children }) => (
            <pre className="ai-code-block">{children}</pre>
          ),
          table: ({ children }) => (
            <div className="ai-table-wrap">
              <table>{children}</table>
            </div>
          )
        }}
      >
        {content || ''}
      </ReactMarkdown>
    </div>
  )
}


function AIResearchMark() {
  return (
    <svg
      viewBox="0 0 64 64"
      width="100%"
      height="100%"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
    >
      {/* Circuit connections */}
      <g
        stroke="currentColor"
        strokeWidth="2.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d="M39 15V10L46 3" />
        <path d="M45 20L53 12V7" />
        <path d="M48 27H57L61 23" />
        <path d="M47 34H59" />
      </g>

      {/* Circuit endpoints */}
      <g fill="currentColor">
        <circle cx="46" cy="3" r="2.5" />
        <circle cx="53" cy="7" r="2.5" />
        <circle cx="61" cy="23" r="2.5" />
        <circle cx="59" cy="34" r="2.5" />
      </g>

      {/* Outer speech / research loop */}
      <path
        d="M42 13C36 9 29 8 22 10C10 13 3 24 4 36C5 48 14 56 27 57V63L39 54C51 51 58 41 58 30"
        stroke="currentColor"
        strokeWidth="4"
        strokeLinecap="round"
        strokeLinejoin="round"
      />

      {/* Robot antenna */}
      <path
        d="M30 16V21"
        stroke="currentColor"
        strokeWidth="2.8"
        strokeLinecap="round"
      />
      <circle cx="30" cy="13" r="3" fill="currentColor" />

      {/* Friendly robot head */}
      <rect
        x="15"
        y="21"
        width="31"
        height="27"
        rx="10"
        fill="currentColor"
      />

      {/* Robot face */}
      <rect
        x="18"
        y="25"
        width="25"
        height="19"
        rx="7"
        fill="#100719"
      />

      {/* Eyes */}
      <circle cx="25" cy="33" r="2.6" fill="#FFFFFF" />
      <circle cx="36" cy="33" r="2.6" fill="#FFFFFF" />

      {/* Friendly smile */}
      <path
        d="M26 38C29 41 33 41 36 38"
        stroke="#FFFFFF"
        strokeWidth="2"
        strokeLinecap="round"
      />

      {/* Side details */}
      <path
        d="M12 29V38M49 29V38"
        stroke="currentColor"
        strokeWidth="2.5"
        strokeLinecap="round"
      />
    </svg>
  )
}




function ResearchResults({
  run,
  canRefreshCampaign,
  onRefreshCampaignWorkflow,
  campaignRefreshBusy,
  campaignRefreshError,
  campaignRefreshStatus,
}) {
  const evidence = run?.output_data?.evidence

  if (!evidence) return null

  const stages = evidence.stages || {}

  const availableStages = [
    ['development', 'Development'],
    ['validation', 'Validation'],
    ['final_holdout', 'Final holdout'],
  ]

  const sections = [
    ['summary', 'Summary'],
    ['performance', 'Performance'],
    ['diagnostics', 'Diagnostics'],
    ['cost_analysis', 'Transaction cost analysis'],
    ['random_baseline', 'Random baseline'],
    ['survivorship_sensitivity', 'Concentration sensitivity'],
    ['analysis', 'Feature and market-regime analysis'],
  ]

  const interpretation = evidence.interpretation

  const isStructuredInterpretation =
    interpretation !== null &&
    typeof interpretation === 'object' &&
    !Array.isArray(interpretation)

  const hasResults = availableStages.some(
    ([key]) =>
      stages[key] &&
      typeof stages[key] === 'object'
  )

  const formatLabel = (value) =>
    String(value || 'not_available')
      .replaceAll('_', ' ')
      .replace(/\b\w/g, (letter) => letter.toUpperCase())

  const statusClass = (value) =>
    String(value || 'unknown')
      .toLowerCase()
      .replace(/[^a-z0-9_-]/g, '-')

  const resolveEvidenceReference = (path) => {
    if (!path) return undefined

    return String(path)
      .split('.')
      .reduce(
        (current, key) => {
          if (
            current === null ||
            current === undefined
          ) {
            return undefined
          }

          return current[key]
        },
        evidence
      )
  }

  const renderEvidenceReferences = (references) => {
    if (
      !Array.isArray(references) ||
      references.length === 0
    ) {
      return null
    }

    return (
      <div className="ai-research-reference-list">
        <h6>Evidence references</h6>

        {references.map((path, index) => {
          const value = resolveEvidenceReference(path)

          const displayValue =
            value === undefined || value === null
              ? 'Unavailable'
              : typeof value === 'object'
                ? JSON.stringify(value)
                : String(value)

          return (
            <div
              className="ai-research-reference"
              key={`${path}-${index}`}
            >
              <span>{path}</span>
              <strong>{displayValue}</strong>
            </div>
          )
        })}
      </div>
    )
  }

  const renderValue = (value, depth = 0) => {
    if (value === null || value === undefined) {
      return <span>Not available</span>
    }

    if (typeof value === 'boolean') {
      return <span>{value ? 'Yes' : 'No'}</span>
    }

    if (Array.isArray(value)) {
      if (!value.length) {
        return <span>None recorded</span>
      }

      return (
        <ul>
          {value.map((item, index) => (
            <li key={index}>
              {renderValue(item, depth + 1)}
            </li>
          ))}
        </ul>
      )
    }

    if (typeof value === 'object') {
      const entries = Object.entries(value)

      if (!entries.length) {
        return <span>None recorded</span>
      }

      if (depth >= 3) {
        return (
          <pre>
            {JSON.stringify(value, null, 2)}
          </pre>
        )
      }

      return (
        <dl className="ai-research-evidence-list">
          {entries.map(([key, nestedValue]) => (
            <div key={key}>
              <dt>{formatLabel(key)}</dt>
              <dd>
                {renderValue(nestedValue, depth + 1)}
              </dd>
            </div>
          ))}
        </dl>
      )
    }

    return <span>{String(value)}</span>
  }

  const renderStructuredInterpretation = () => {
    const findings = Array.isArray(interpretation.findings)
      ? interpretation.findings
      : []

    const limitations = Array.isArray(interpretation.limitations)
      ? interpretation.limitations
      : []

    const validation =
      interpretation.validation_assessment || {}

    const nextStep = interpretation.next_step || {}

    const action = nextStep.action || 'no_recommendation'

    return (
      <div className="ai-research-intelligence">

        {/* Overall assessment */}
        <section className="ai-research-overview">
          <div className="ai-research-overview-heading">
            <div>
              <span className="ai-research-section-label">
                RESEARCH ASSESSMENT
              </span>

              <h5>
                {formatLabel(
                  interpretation.overall_assessment
                )}
              </h5>
            </div>

            <div className="ai-research-status-group">
              <span
                className={`ai-research-status ai-research-status-${statusClass(
                  interpretation.status
                )}`}
              >
                {formatLabel(interpretation.status)}
              </span>
            </div>
          </div>

          <p className="ai-research-executive-summary">
            {interpretation.executive_summary ||
              'No executive summary was supplied.'}
          </p>

          <div className="ai-research-question-grid">
            <div>
              <span>Research question</span>
              <p>
                {interpretation.research_question ||
                  'Not supplied'}
              </p>
            </div>

            <div>
              <span>Hypothesis</span>
              <p>
                {interpretation.hypothesis ||
                  'Not supplied'}
              </p>
            </div>
          </div>
        </section>

        {/* Recommended next investigation */}
        <section className="ai-research-next-step">
          <div className="ai-research-next-step-heading">
            <div>
              <span className="ai-research-section-label">
                NEXT INVESTIGATION
              </span>
              <h5>
                {nextStep.title || 'No recommendation'}
              </h5>
            </div>

            <span
              className={`ai-research-action ai-research-action-${statusClass(
                action
              )}`}
            >
              {formatLabel(action)}
            </span>
          </div>

          <p>
            {nextStep.rationale ||
              'No rationale was supplied.'}
          </p>

          {action === 'follow_up_experiment' && (
            <div className="ai-research-proposal-details">
              <div>
                <span>Research question</span>
                <p>{nextStep.research_question}</p>
              </div>

              <div>
                <span>Hypothesis</span>
                <p>{nextStep.hypothesis}</p>
              </div>

              <div>
                <span>Single controlled change</span>
                <p>{nextStep.single_change}</p>
              </div>
            </div>
          )}

          {renderEvidenceReferences(nextStep.evidence_refs)}

          {action === 'follow_up_experiment' &&
            canRefreshCampaign && (
              <div className="ai-research-campaign-link">
                <p>
                  This recommendation is linked to the existing
                  research campaign. The campaign workflow uses
                  the persisted recommendation and invokes the
                  follow-up Designer.
                </p>

                <button
                  type="button"
                  className="ai-proposal-refresh"
                  onClick={onRefreshCampaignWorkflow}
                  disabled={campaignRefreshBusy}
                >
                  {campaignRefreshBusy
                    ? 'Checking campaign...'
                    : 'Check campaign follow-up'}
                </button>

                {campaignRefreshStatus && (
                  <p
                    className="ai-proposal-success"
                    role="status"
                  >
                    {campaignRefreshStatus}
                  </p>
                )}

                {campaignRefreshError && (
                  <p
                    className="ai-proposal-error"
                    role="alert"
                  >
                    {campaignRefreshError}
                  </p>
                )}
              </div>
            )}
        </section>

        {/* Findings */}
        <section className="ai-research-intelligence-section">
          <div className="ai-research-section-heading">
            <div>
              <span className="ai-research-section-label">
                DETERMINISTIC EVIDENCE
              </span>
              <h5>Key findings</h5>
            </div>

            <span className="ai-research-count">
              {findings.length} findings
            </span>
          </div>

          {findings.length > 0 ? (
            <div className="ai-research-findings">
              {findings.map((finding, index) => (
                <article
                  className="ai-research-finding"
                  key={`${finding.title}-${index}`}
                >
                  <div className="ai-research-finding-heading">
                    <h6>{finding.title}</h6>

                    <span>
                      {formatLabel(finding.stage)}
                      {' · '}
                      {formatLabel(finding.category)}
                    </span>
                  </div>

                  <p>{finding.explanation}</p>

                  {renderEvidenceReferences(
                    finding.evidence_refs
                  )}
                </article>
              ))}
            </div>
          ) : (
            <p className="ai-research-empty">
              No decision-relevant findings were returned.
            </p>
          )}
        </section>

        {/* Validation */}
        <section className="ai-research-validation">
          <div className="ai-research-section-heading">
            <div>
              <span className="ai-research-section-label">
                OUT-OF-SAMPLE CHECK
              </span>
              <h5>Validation assessment</h5>
            </div>

            <span
              className={`ai-research-status ai-research-status-${statusClass(
                validation.status
              )}`}
            >
              {formatLabel(validation.status)}
            </span>
          </div>

          <p>
            {validation.explanation ||
              'No validation assessment is available.'}
          </p>

          {renderEvidenceReferences(
            validation.evidence_refs
          )}
        </section>

        {/* Limitations */}
        <section className="ai-research-limitations">
          <div className="ai-research-section-heading">
            <div>
              <span className="ai-research-section-label">
                INTERPRETATION CAVEATS
              </span>
              <h5>Limitations</h5>
            </div>

            <span className="ai-research-count">
              {limitations.length} recorded
            </span>
          </div>

          {limitations.length > 0 ? (
            <div className="ai-research-limitation-list">
              {limitations.map((limitation, index) => (
                <article
                  className="ai-research-limitation"
                  key={`${limitation.category}-${index}`}
                >
                  <strong>
                    {formatLabel(limitation.category)}
                  </strong>

                  <p>{limitation.description}</p>

                  {renderEvidenceReferences(
                    limitation.evidence_refs
                  )}
                </article>
              ))}
            </div>
          ) : (
            <p className="ai-research-empty">
              No additional limitations were returned by the
              interpretation layer. This does not mean the
              research is free of limitations.
            </p>
          )}
        </section>
      </div>
    )
  }

  return (
    <section className="ai-research-results">
      <div className="ai-research-results-heading">
        <div>
          <span className="ai-research-section-label">
            RESEARCH WORKSPACE
          </span>
          <h4>Experiment results</h4>
        </div>

        {evidence.experiment_id && (
          <span className="ai-research-run-id">
            Run <code>{evidence.experiment_id}</code>
          </span>
        )}
      </div>

      {evidence.commit_sha && (
        <p className="ai-research-commit">
          Code revision: <code>{evidence.commit_sha}</code>
        </p>
      )}

      {isStructuredInterpretation ? (
        renderStructuredInterpretation()
      ) : typeof interpretation === 'string' &&
        interpretation.trim() ? (
        <div className="ai-research-interpretation">
          <h5>AI interpretation</h5>
          <MarkdownMessage content={interpretation} />
        </div>
      ) : (
        <div
          className="ai-research-fallback"
          role="status"
        >
          <strong>Structured interpretation unavailable</strong>
          <p>
            The deterministic research evidence is still available
            below. No AI-generated conclusion is being displayed.
          </p>
        </div>
      )}

      <div className="ai-research-raw-evidence">
        <div className="ai-research-raw-evidence-heading">
          <div>
            <span className="ai-research-section-label">
              AUDITABLE RESULTS
            </span>
            <h5>Detailed stage evidence</h5>
          </div>

          <span>
            Development · Validation · Final holdout
          </span>
        </div>

        {availableStages.map(([key, label]) => {
          const stage = stages[key]

          return (
            <details
              key={key}
              className={`ai-research-stage ai-research-stage-${key}`}
            >
              <summary>
                <span>{label}</span>
                <small>
                  {stage
                    ? 'Evidence available'
                    : 'Evidence not supplied'}
                </small>
              </summary>

              {stage ? (
                <>
                  {sections.map(([section, title]) => {
                    const value = stage[section]

                    if (
                      value === undefined ||
                      value === null
                    ) {
                      return null
                    }

                    return (
                      <details
                        key={section}
                        className="ai-research-stage-section"
                      >
                        <summary>{title}</summary>
                        {renderValue(value)}
                      </details>
                    )
                  })}

                  {stage.warnings?.length > 0 && (
                    <div className="ai-research-stage-warnings">
                      <h6>Warnings</h6>
                      {renderValue(stage.warnings)}
                    </div>
                  )}
                </>
              ) : (
                <p className="ai-research-empty">
                  Evidence for this stage was not supplied.
                </p>
              )}
            </details>
          )
        })}

        {!hasResults && (
          <p className="ai-research-empty">
            No structured stage evidence was supplied.
          </p>
        )}
      </div>
    </section>
  )
}



function ProposalCard({
  message,
  busy,
  runStatuses,
  sessionId,
  onRefreshMessages,
  isLatestCampaignProposal,
  onApprove,
  onReject,
  onStopCampaign,
  onRefresh
}) {
  const metadata = message.metadata || {}
  const ledgerId = metadata.ledger_id
  const runId = metadata.agent_run_id
  const workflowStatus = metadata.workflow_status
  const campaignId = metadata.campaign_id
  const campaignMode = metadata.campaign_mode
  const persisted = runStatuses[runId]
  const runState = persisted?.run?.status
  const approvalState = persisted?.proposal?.approval_status

  const isTerminal = ['completed', 'failed', 'cancelled', 'rejected']
    .includes(runState) || approvalState === 'rejected'

  const shouldTrackRun =
    Boolean(runId) &&
    approvalState === 'approved' &&
    !isTerminal

  const runProgress = useAgentRunProgress(
    API_BASE_URL,
    runId,
    shouldTrackRun
  )

  const campaignProgress = useAutoCampaignProgress(
    API_BASE_URL,
    sessionId,
    campaignId,
    Boolean(
      sessionId &&
      campaignId &&
      campaignMode === 'auto' &&
      approvalState === 'approved' &&
      isLatestCampaignProposal
    )
  )

  const campaignStatus =
    persisted?.campaign?.status ||
    campaignProgress.status

  const terminalCampaignStates = [
    'completed',
    'failed',
    'stopped',
  ]

  const canStopCampaign =
    Boolean(campaignId) &&
    !terminalCampaignStates.includes(campaignStatus) &&
    approvalState !== 'rejected'

  useEffect(() => {
    const terminalCampaignStates = [
      'completed',
      'failed',
      'stopped',
      'paused',
    ]

    if (
      campaignMode !== 'auto' ||
      !campaignId ||
      !isLatestCampaignProposal ||
      approvalState !== 'approved' ||
      terminalCampaignStates.includes(campaignProgress.status)
    ) {
      return undefined
    }

    let cancelled = false
    let timeoutId

    const refreshConversation = async () => {
      try {
        await onRefreshMessages(sessionId)
      } catch (error) {
        console.error(
          'Could not refresh campaign conversation:',
          error
        )
      }

      if (!cancelled) {
        timeoutId = window.setTimeout(
          refreshConversation,
          3000
        )
      }
    }

    timeoutId = window.setTimeout(
      refreshConversation,
      3000
    )

    return () => {
      cancelled = true
      window.clearTimeout(timeoutId)
    }
  }, [
    campaignMode,
    campaignId,
    isLatestCampaignProposal,
    approvalState,
    campaignProgress.status,
    sessionId,
    onRefreshMessages,
  ])

  const [acknowledgeDevelopmentOnly, setAcknowledgeDevelopmentOnly] =
    useState(false)

  const [requiresDevelopmentAcknowledgement, setRequiresDevelopmentAcknowledgement] =
    useState(false)

  const [actionError, setActionError] = useState('')
  const [actionStatus, setActionStatus] = useState('')
  const [campaignRefreshBusy, setCampaignRefreshBusy] =
    useState(false)

  const [campaignRefreshError, setCampaignRefreshError] =
    useState('')

  const [campaignRefreshStatus, setCampaignRefreshStatus] =
    useState('')

  if (workflowStatus !== 'proposal_saved' || !ledgerId || !runId) {
    return <MarkdownMessage content={message.content} />
  }

  const effectiveStatus =
    approvalState === 'rejected'
      ? 'rejected'
      : runState === 'completed'
        ? 'completed'
        : runState === 'failed'
          ? 'failed'
          : runState === 'cancelled'
            ? 'cancelled'
            : runState === 'running'
              ? 'running'
              : approvalState === 'approved' &&
                ['pending', 'awaiting_approval'].includes(runState)
                ? 'approved'
                : runState === 'awaiting_approval'
                  ? 'awaiting_approval'
                  : runState || 'unknown'

  const statusLabels = {
    awaiting_approval: 'PENDING APPROVAL',
    approved: 'APPROVED / QUEUED',
    pending: 'QUEUED',
    running: 'RUNNING',
    completed: 'COMPLETED',
    failed: 'FAILED',
    cancelled: 'CANCELLED',
    rejected: 'REJECTED',
    unknown: 'STATUS UNKNOWN'
  }

  const campaignLifecycle = {
    awaiting_approval: {
      label: 'Waiting for your approval',
      description: 'The proposal is ready. Research will start after you approve it.',
    },
    approved: {
      label: 'Approved — queued',
      description: 'Your proposal has been approved and is waiting for execution.',
    },
    pending: {
      label: 'Queued',
      description: 'The experiment is waiting to start.',
    },
    running: {
      label: 'Experiment in progress',
      description: 'The deterministic research engine is executing the experiment.',
    },
    completed: {
      label: 'Experiment completed',
      description: 'The experiment has finished. Results are available for interpretation.',
    },
    failed: {
      label: 'Experiment failed',
      description: 'Execution failed. Review the backend error and logs.',
    },
    cancelled: {
      label: 'Experiment cancelled',
      description: 'This experiment was cancelled.',
    },
    rejected: {
      label: 'Proposal rejected',
      description: 'This proposal will not be executed.',
    },
  }

  const lifecycle = campaignLifecycle[effectiveStatus] || {
    label: 'Status unavailable',
    description: 'Refresh the proposal status to retrieve the latest state.',
  }

  const canDecide =
    approvalState === 'pending' &&
    runState === 'awaiting_approval'

  async function handleApprove() {
    setActionError('')
    setActionStatus('')

    try {
      await onApprove({
        ledgerId,
        acknowledgeDevelopmentOnly
      })

      setActionStatus('Approval submitted. Research has been queued.')
      setRequiresDevelopmentAcknowledgement(false)
    } catch (error) {
      if (
        error.status === 400 &&
        error.message.toLowerCase().includes('development-only')
      ) {
        setRequiresDevelopmentAcknowledgement(true)
        setActionError(
          'This proposal does not include complete validation and holdout stages. Review the limitation and explicitly acknowledge it before proceeding.'
        )
        return
      }

      setActionError(error.message)
    }
  }

  async function handleReject() {
    setActionError('')
    setActionStatus('')

    try {
      await onReject({ ledgerId })
      setActionStatus('Proposal rejected.')
    } catch (error) {
      setActionError(error.message)
    }
  }

  async function handleStopCampaign() {
    const confirmed = window.confirm(
      'Stop this research campaign? Any currently running research operation will finish safely before execution stops.'
    )

    if (!confirmed) return

    setActionError('')
    setActionStatus('')

    try {
      await onStopCampaign({ campaignId })

      setActionStatus(
        'Campaign stop requested. The current operation will finish safely.'
      )

      await onRefresh(runId)
    } catch (error) {
      setActionError(error.message)
    }
  }


  async function handleRefreshCampaignWorkflow() {
    if (!campaignId || !runId || !sessionId) {
      setCampaignRefreshError(
        'The research campaign, run or session ID is missing.'
      )
      return
    }

    setCampaignRefreshBusy(true)
    setCampaignRefreshError('')
    setCampaignRefreshStatus('')

    try {
      // Refresh the original run and its campaign state.
      const refreshedRun = await onRefresh(runId)

      // Fetch all persisted conversation messages.
      // A semi-auto campaign follow-up appears here as
      // a normal proposal_saved message.
      const refreshedMessages = await onRefreshMessages(sessionId)

      const campaign =
        refreshedRun?.campaign ||
        persisted?.campaign ||
        null

      const followUpProposal = (
        Array.isArray(refreshedMessages)
          ? refreshedMessages
          : []
      ).find((item) => {
        const metadata = item.metadata || {}

        return (
          item.role === 'assistant' &&
          metadata.workflow_status === 'proposal_saved' &&
          String(metadata.campaign_id || '') === String(campaignId) &&
          String(metadata.ledger_id || '') !== String(ledgerId)
        )
      })

      // --------------------------------------------------
      // SEMI-AUTO CAMPAIGN
      // --------------------------------------------------

      if (followUpProposal) {
        setCampaignRefreshStatus(
          'The campaign follow-up proposal is now available in this conversation. Review its proposal card and approve or reject it there.'
        )

        return
      }

      // --------------------------------------------------
      // AUTO CAMPAIGN
      // --------------------------------------------------

      if (
        campaignMode === 'auto' &&
        campaign?.status === 'running'
      ) {
        setCampaignRefreshStatus(
          'The campaign has queued its next experiment automatically. Monitor the campaign lifecycle above for execution progress.'
        )

        return
      }

      // --------------------------------------------------
      // CAMPAIGN STILL PROCESSING
      // --------------------------------------------------

      if (
        campaign?.status === 'analysing' ||
        campaign?.status === 'proposing_next'
      ) {
        setCampaignRefreshStatus(
          'The campaign is processing the evidence-backed follow-up. No additional proposal has been created from this button. Check again shortly.'
        )

        return
      }

      // --------------------------------------------------
      // PAUSED CAMPAIGN
      // --------------------------------------------------

      if (campaign?.status === 'paused') {
        setCampaignRefreshError(
          campaign.stop_reason ||
          'The campaign is paused and requires manual review.'
        )

        return
      }

      // --------------------------------------------------
      // TERMINAL OR OTHER STATES
      // --------------------------------------------------

      if (campaign?.status === 'completed') {
        setCampaignRefreshStatus(
          'The research campaign has completed its configured experiment limit.'
        )

        return
      }

      if (
        campaign?.status === 'stopped' ||
        campaign?.status === 'failed'
      ) {
        setCampaignRefreshError(
          campaign.stop_reason ||
          `The campaign is ${campaign.status}.`
        )

        return
      }

      setCampaignRefreshStatus(
        `Campaign status: ${campaign?.status || 'Unavailable'}. Refresh the status again if the follow-up is still being processed.`
      )

    } catch (error) {
      setCampaignRefreshError(
        error.message ||
        'Could not refresh the campaign workflow.'
      )

    } finally {
      setCampaignRefreshBusy(false)
    }
  }

  return (
    <div className="ai-proposal-card">
      <div className="ai-proposal-card-header">
        <div>
          <span className="ai-proposal-eyebrow">RESEARCH PROPOSAL</span>
          <h3>
            {effectiveStatus === 'awaiting_approval'
              ? 'Experiment awaiting your decision'
              : 'Research experiment'}
          </h3>
        </div>

        <span className="ai-proposal-status">
          {statusLabels[effectiveStatus] || effectiveStatus.toUpperCase()}
        </span>
      </div>

      <div className="ai-proposal-content">
        <MarkdownMessage content={message.content} />
      </div>

      <div className="ai-proposal-identifiers">
        <div>
          <span>Ledger ID</span>
          <code>{ledgerId}</code>
        </div>
        <div>
          <span>Agent run ID</span>
          <code>{runId}</code>
        </div>
        {campaignId && (
          <div>
            <span>Campaign</span>
            <code>{campaignId}</code>
            <span>
              Mode: {campaignMode === 'auto' ? 'Auto' : 'Semi-auto'}
            </span>
          </div>
        )}
      </div>

      <div className="ai-campaign-lifecycle">
        <div className="ai-campaign-lifecycle-header">
          <strong>Research lifecycle</strong>
          <span>{lifecycle.label}</span>
        </div>

        <p>{lifecycle.description}</p>

        {campaignId && (
          <div className="ai-campaign-lifecycle-details">
            <p>
              Campaign status:{' '}
              <strong>{campaignStatus || 'Refreshing status'}</strong>
            </p>

            {persisted?.campaign?.completed_experiments != null && (
              <p>
                Completed experiments:{' '}
                {persisted.campaign.completed_experiments}/
                {persisted.campaign.max_experiments}
              </p>
            )}

            {(persisted?.campaign?.next_action ||
              campaignProgress.nextAction) && (
                <p>
                  Next action:{' '}
                  {persisted?.campaign?.next_action ||
                    campaignProgress.nextAction}
                </p>
              )}

            {persisted?.campaign?.stop_reason && (
              <p>
                Campaign explanation:{' '}
                {persisted.campaign.stop_reason}
              </p>
            )}
          </div>
        )}
      </div>


      {runState === 'completed' && persisted?.run && (
        <ResearchResults
          run={persisted.run}
          canRefreshCampaign={Boolean(campaignId)}
          onRefreshCampaignWorkflow={handleRefreshCampaignWorkflow}
          campaignRefreshBusy={campaignRefreshBusy}
          campaignRefreshError={campaignRefreshError}
          campaignRefreshStatus={campaignRefreshStatus}
        />
      )}


      {shouldTrackRun && (
        <div className="ai-proposal-progress">
          <h4>Experiment execution</h4>

          <p>
            {runProgress.stage || 'Waiting for execution updates'}
          </p>

          <div className="ai-progress-track">
            <div
              className="ai-progress-fill"
              style={{
                width: `${Math.min(99, runProgress.progress || 0)}%`
              }}
            />
          </div>

          <small>
            {runProgress.progress || 0}% · {runProgress.status || 'Connecting'}
          </small>

          {runProgress.error && (
            <p role="alert">{runProgress.error}</p>
          )}

          {campaignMode === 'auto' && campaignId && (
            <div className="ai-campaign-progress">
              <h4>Overall campaign progress</h4>

              <p>{campaignProgress.campaignStage || 'Tracking campaign'}</p>

              <div className="ai-progress-track">
                <div
                  className="ai-progress-fill"
                  style={{
                    width: `${Math.min(
                      100,
                      campaignProgress.campaignProgress || 0
                    )}%`
                  }}
                />
              </div>

              <small>
                {Math.round(campaignProgress.campaignProgress || 0)}% ·
                {' '}{campaignProgress.completedExperiments || 0}/
                {campaignProgress.maxExperiments || 3} experiments completed
              </small>
              {campaignProgress.currentIteration && (
                <p>
                  Current iteration: {campaignProgress.currentIteration}
                </p>
              )}

              {campaignProgress.experimentStage && (
                <p>
                  Current experiment: {campaignProgress.experimentStage}
                </p>
              )}

              {campaignProgress.nextAction && (
                <p>
                  Next action: {campaignProgress.nextAction}
                </p>
              )}
            </div>
          )}
        </div>
      )}

      {actionError && (
        <div className="ai-proposal-error" role="alert">
          {actionError}
        </div>
      )}

      {requiresDevelopmentAcknowledgement && (
        <label className="ai-proposal-acknowledgement">
          <input
            type="checkbox"
            checked={acknowledgeDevelopmentOnly}
            onChange={(event) =>
              setAcknowledgeDevelopmentOnly(event.target.checked)
            }
          />
          <span>
            I understand this is a development-only run and does not
            provide complete validation or final holdout evidence.
          </span>
        </label>
      )}

      {actionStatus && (
        <div className="ai-proposal-success" role="status">
          {actionStatus}
        </div>
      )}

      <div className="ai-proposal-actions">
        {canDecide && (
          <>
            <button
              type="button"
              className="ai-proposal-approve"
              onClick={handleApprove}
              disabled={
                busy ||
                (requiresDevelopmentAcknowledgement &&
                  !acknowledgeDevelopmentOnly)
              }
            >
              {busy ? 'Processing…' : 'Approve proposal'}
            </button>

            <button
              type="button"
              className="ai-proposal-reject"
              onClick={handleReject}
              disabled={busy}
            >
              Reject
            </button>
          </>
        )}

        {canStopCampaign && (
          <button
            type="button"
            className="ai-proposal-reject"
            onClick={handleStopCampaign}
            disabled={busy}
          >
            Stop campaign
          </button>
        )}

        <button
          type="button"
          className="ai-proposal-refresh"
          onClick={async () => {
            await onRefresh(runId)

            if (sessionId) {
              await onRefreshMessages(sessionId)
            }
          }}
          disabled={busy}
        >
          Refresh status
        </button>
      </div>

      <p className="ai-proposal-disclaimer">
        {effectiveStatus === 'awaiting_approval'
          ? 'This proposal has not been executed. Approval queues the deterministic research pipeline.'
          : effectiveStatus === 'rejected'
            ? 'This proposal was rejected and will not be executed.'
            : effectiveStatus === 'completed'
              ? 'The deterministic research execution has completed.'
              : effectiveStatus === 'failed'
                ? 'The research execution failed. Check the backend logs for details.'
                : 'The proposal decision and execution state are retrieved from the backend.'}
      </p>
    </div>
  )
}

export default function AIResearchAssistant() {
  const [sessions, setSessions] = useState([])
  const [activeSessionId, setActiveSessionId] = useState('')
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [actionBusy, setActionBusy] = useState(false)
  const [initializing, setInitializing] = useState(true)
  const [error, setError] = useState('')
  const [runStatuses, setRunStatuses] = useState({})
  const [campaignMode, setCampaignMode] = useState('semi_auto')

  const conversationRef = useRef(null)
  const inputRef = useRef(null)
  const pendingMessageIdRef = useRef(null)


  const loadMessages = useCallback(async (sessionId) => {
    if (!sessionId) return []

    const data = await api(
      `/ai-research/sessions/${sessionId}/messages`
    )

    const rows = data.messages || []
    setMessages(rows)

    const runIds = [
      ...new Set(
        rows
          .filter(
            (message) =>
              message.role === 'assistant' &&
              message.metadata?.workflow_status === 'proposal_saved' &&
              message.metadata?.agent_run_id
          )
          .map((message) => message.metadata.agent_run_id)
      )
    ]

    const statuses = await Promise.all(
      runIds.map(async (runId) => {
        try {
          const result = await api(
            `/ai-research/sessions/${sessionId}/runs/${runId}`
          )

          return [runId, result]
        } catch {
          return null
        }
      })
    )

    setRunStatuses((current) => ({
      ...current,
      ...Object.fromEntries(statuses.filter(Boolean))
    }))

    // Return the freshly loaded messages so the campaign
    // recommendation UI can identify its persisted follow-up.
    return rows
  }, [])


  const loadSessions = useCallback(async () => {
    const data = await api('/ai-research/sessions')
    const rows = data.sessions || []

    setSessions(rows)
    return rows
  }, [])

  const createSession = useCallback(async () => {
    const data = await api('/ai-research/sessions', {
      method: 'POST',
      body: JSON.stringify({
        title: 'New Research Chat'
      })
    })

    const session = data.session

    setSessions((current) => [
      session,
      ...current.filter((item) => item.id !== session.id)
    ])

    setActiveSessionId(session.id)
    setMessages([])
    setRunStatuses({})

    return session.id
  }, [])

  useEffect(() => {
    let cancelled = false

    async function initialize() {
      try {
        const rows = await loadSessions()

        if (cancelled) return

        if (rows.length > 0) {
          setActiveSessionId(rows[0].id)
        } else {
          await createSession()
        }
      } catch (err) {
        if (!cancelled) setError(err.message)
      } finally {
        if (!cancelled) setInitializing(false)
      }
    }

    initialize()

    return () => {
      cancelled = true
    }
  }, [loadSessions, createSession])

  useEffect(() => {
    if (!activeSessionId) return

    loadMessages(activeSessionId).catch((err) => {
      setError(err.message)
    })
  }, [activeSessionId, loadMessages])

  useEffect(() => {
    const element = conversationRef.current

    if (element) {
      element.scrollTop = element.scrollHeight
    }
  }, [messages, loading])

  async function handleNewChat() {
    if (loading || actionBusy) return

    setError('')
    pendingMessageIdRef.current = null
    setInput('')

    try {
      await createSession()
      inputRef.current?.focus()
    } catch (err) {
      setError(err.message)
    }
  }

  async function handleSend(event) {
    event.preventDefault()

    const message = input.trim()

    if (!message || loading || initializing || actionBusy) return

    setError('')
    setLoading(true)

    let sessionId = activeSessionId

    const clientMessageId =
      pendingMessageIdRef.current ||
      (globalThis.crypto?.randomUUID
        ? globalThis.crypto.randomUUID()
        : `msg-${Date.now()}-${Math.random().toString(36).slice(2)}`)

    pendingMessageIdRef.current = clientMessageId

    try {
      if (!sessionId) {
        sessionId = await createSession()
      }

      const alreadyDisplayed = messages.some(
        (item) =>
          item.role === 'user' &&
          item.metadata?.client_message_id === clientMessageId
      )

      if (!alreadyDisplayed) {
        setMessages((current) => [
          ...current,
          {
            id: `temp-${clientMessageId}`,
            role: 'user',
            content: message,
            metadata: {
              client_message_id: clientMessageId
            }
          }
        ])
      }

      setInput('')

      let completedResponse = null

      await streamChat(
        `/ai-research/sessions/${sessionId}/chat/stream`,
        {
          message,
          client_message_id: clientMessageId,
          campaign_mode: campaignMode
        },
        (event, data) => {
          if (event === 'started') {
            setError('')
          }

          if (event === 'completed') {
            completedResponse = data
          }

          if (event === 'error') {
            throw new Error(
              data.detail?.message ||
              data.detail ||
              'Research assistant failed.'
            )
          }
        }
      )

      if (!completedResponse) {
        throw new Error('The stream ended without a completed response.')
      }

      pendingMessageIdRef.current = null

      await loadMessages(sessionId)
      await loadSessions()
    } catch (err) {
      setError(err.message)
      setInput(message)

      if (sessionId) {
        await loadMessages(sessionId).catch(() => { })
      }
    } finally {
      setLoading(false)
      inputRef.current?.focus()
    }
  }

  async function handleRenameChat(session) {
    const newTitle = window.prompt(
      'Rename conversation:',
      session.title || 'Research conversation'
    )

    if (newTitle === null) return

    const title = newTitle.trim()

    if (!title) {
      setError('Chat title cannot be empty.')
      return
    }

    try {
      const result = await api(
        `/ai-research/sessions/${session.id}`,
        {
          method: 'PATCH',
          body: JSON.stringify({ title })
        }
      )

      setSessions(current =>
        current.map(item =>
          item.id === session.id
            ? result.session
            : item
        )
      )
    } catch (err) {
      setError(err.message)
    }
  }

  async function handleDeleteChat(session) {
    const confirmed = window.confirm(
      `Delete "${session.title || 'Research conversation'}"? This removes it from chat history. Research records are retained.`
    )

    if (!confirmed) return

    try {
      await api(
        `/ai-research/sessions/${session.id}`,
        { method: 'DELETE' }
      )

      const remaining = sessions.filter(
        item => item.id !== session.id
      )

      setSessions(remaining)

      if (activeSessionId === session.id) {
        if (remaining.length > 0) {
          selectSession(remaining[0].id)
        } else {
          await createSession()
        }
      }
    } catch (err) {
      setError(err.message)
    }
  }

  async function handleApprove({
    ledgerId,
    acknowledgeDevelopmentOnly
  }) {
    if (!activeSessionId) return

    setActionBusy(true)

    try {
      const result = await api(
        `/ai-research/sessions/${activeSessionId}/ledger/${ledgerId}/approve`,
        {
          method: 'POST',
          body: JSON.stringify({
            acknowledge_development_only:
              acknowledgeDevelopmentOnly
          })
        }
      )

      if (result.agent_run_id) {
        await refreshRunStatus(result.agent_run_id)
      }

      await loadMessages(activeSessionId)
    } finally {
      setActionBusy(false)
    }
  }

  async function handleReject({ ledgerId }) {
    if (!activeSessionId) return

    const confirmed = window.confirm(
      'Reject this research proposal? It will not be executed.'
    )

    if (!confirmed) return

    setActionBusy(true)

    try {
      await api(
        `/ai-research/sessions/${activeSessionId}/ledger/${ledgerId}/reject`,
        {
          method: 'POST',
          body: JSON.stringify({
            reason: 'Rejected by user'
          })
        }
      )

      await loadMessages(activeSessionId)
    } finally {
      setActionBusy(false)
    }
  }

  async function handleStopCampaign({ campaignId }) {
    if (!activeSessionId || !campaignId) {
      throw new Error('Campaign or session ID is missing.')
    }

    setActionBusy(true)

    try {
      await api(
        `/ai-research/sessions/${activeSessionId}/campaigns/${campaignId}/stop`,
        {
          method: 'POST',
        }
      )

      await loadMessages(activeSessionId)
    } finally {
      setActionBusy(false)
    }
  }

  async function refreshRunStatus(runId) {
    if (!activeSessionId || !runId) return

    try {
      const result = await api(
        `/ai-research/sessions/${activeSessionId}/runs/${runId}`
      )

      setRunStatuses((current) => ({
        ...current,
        [runId]: result
      }))

      return result
    } catch (err) {
      setError(`Could not refresh research status: ${err.message}`)
      return null
    }
  }

  function selectSession(sessionId) {
    if (loading || actionBusy) return

    setError('')
    setInput('')
    pendingMessageIdRef.current = null
    setRunStatuses({})
    setActiveSessionId(sessionId)
  }

  const latestCampaignProposal = [...messages]
    .reverse()
    .find(
      (message) =>
        message.role === 'assistant' &&
        message.metadata?.workflow_status === 'proposal_saved' &&
        ['auto', 'semi_auto'].includes(
          message.metadata?.campaign_mode
        ) &&
        message.metadata?.campaign_id
    )

  return (
    <section className="ai-chat-page">
      <style>{`
        .ai-proposal-card {
          margin-top: 16px;
          padding: 17px;
          border: 1px solid #24536a;
          border-radius: 10px;
          background: #091b29;
        }
        .ai-proposal-card-header {
          display: flex;
          justify-content: space-between;
          align-items: flex-start;
          flex-wrap: wrap;
          gap: 12px;
          padding-bottom: 13px;
          border-bottom: 1px solid #1c394c;
        }
        .ai-proposal-eyebrow {
          color: #48cde8;
          font-size: 9px;
          font-weight: 800;
          letter-spacing: 1.3px;
        }
        .ai-proposal-card h3 {
          margin: 6px 0 0;
          color: #e3f2fa;
          font-size: 15px;
        }
        .ai-proposal-status {
          padding: 5px 8px;
          border: 1px solid #80652e;
          border-radius: 5px;
          color: #f0ce83;
          font-size: 9px;
          font-weight: 800;
        }
        .ai-proposal-content {
          padding: 15px 0 5px;
        }
        .ai-proposal-identifiers {
          display: grid;
          gap: 8px;
          padding: 12px;
          border: 1px solid #1c3548;
          border-radius: 7px;
          background: #071521;
        }
        .ai-proposal-identifiers div {
          display: grid;
          gap: 4px;
          min-width: 0;
        }
        .ai-proposal-identifiers span {
          color: #718da1;
          font-size: 9px;
        }
        .ai-proposal-identifiers code {
          color: #9bdced;
          font-size: 10px;
          overflow-wrap: anywhere;
        }
        .ai-proposal-actions {
          display: flex;
          flex-wrap: wrap;
          gap: 8px;
          margin-top: 14px;
        }
        .ai-proposal-actions button {
          padding: 9px 12px;
          border: 1px solid #31536a;
          border-radius: 6px;
          background: #10283a;
          color: #c9e1ed;
          font-size: 10px;
          font-weight: 700;
          cursor: pointer;
        }
        .ai-proposal-actions button:disabled {
          opacity: .45;
          cursor: not-allowed;
        }
        .ai-proposal-actions .ai-proposal-approve {
          border-color: #187b70;
          background: #0d3b38;
          color: #9ce8d4;
        }
        .ai-proposal-actions .ai-proposal-reject {
          border-color: #75434a;
          background: #321e25;
          color: #f0b2b6;
        }
        .ai-proposal-acknowledgement {
          display: flex;
          align-items: flex-start;
          gap: 9px;
          margin-top: 13px;
          padding: 11px;
          border: 1px solid #80652e;
          border-radius: 7px;
          color: #e8d5a5;
          font-size: 11px;
          line-height: 1.6;
        }
        .ai-proposal-acknowledgement input {
          margin-top: 3px;
        }
        .ai-proposal-error,
        .ai-proposal-success {
          margin-top: 12px;
          padding: 10px;
          border-radius: 6px;
          font-size: 11px;
          line-height: 1.6;
        }
        .ai-proposal-error {
          border: 1px solid #75434a;
          background: #291920;
          color: #f0b2b6;
        }
        .ai-proposal-success {
          border: 1px solid #246b5d;
          background: #102a29;
          color: #9ce8d4;
        }
        .ai-proposal-disclaimer {
          margin: 12px 0 0;
          color: #71899a;
          font-size: 9px;
          line-height: 1.5;
        }
      `}</style>

      <aside className="ai-chat-sidebar">
        <div className="ai-chat-sidebar-top">
          <div className="ai-chat-brand">
            <span className="ai-chat-brand-icon">
              <AIResearchMark />
            </span>
            <div>
              <strong>Research AI</strong>
              <small>Stock Scanner</small>
            </div>
          </div>

          <button
            className="ai-new-chat-button"
            onClick={handleNewChat}
            disabled={loading || actionBusy}
          >
            + New chat
          </button>
        </div>

        <div className="ai-chat-history-label">
          RECENT CONVERSATIONS
        </div>

        <div className="ai-chat-session-list">
          {sessions.map((session) => (
            <div
              key={session.id}
              className={`ai-chat-session-row ${session.id === activeSessionId ? 'active' : ''
                }`}
            >
              <button
                type="button"
                className="ai-chat-session"
                onClick={() => selectSession(session.id)}
                disabled={loading || actionBusy}
              >
                <span className="ai-chat-session-title">
                  {session.title || 'Research conversation'}
                </span>

                <small>
                  {formatDate(session.updated_at || session.created_at)}
                </small>
              </button>

              <div className="ai-chat-session-actions">
                <button
                  type="button"
                  title="Rename chat"
                  onClick={() => handleRenameChat(session)}
                  disabled={loading || actionBusy}
                >
                  ✎
                </button>

                <button
                  type="button"
                  title="Delete chat"
                  onClick={() => handleDeleteChat(session)}
                  disabled={loading || actionBusy}
                >
                  ×
                </button>
              </div>
            </div>
          ))}

          {sessions.length === 0 && !initializing && (
            <p className="ai-chat-empty-history">
              Your conversations will appear here.
            </p>
          )}
        </div>

        <div className="ai-chat-sidebar-footer">
          <span className="ai-online-dot" />
          Research assistant
          <small>Conversational mode</small>
        </div>
      </aside>

      <main className="ai-chat-main">
        <header className="ai-chat-header">
          <div>
            <span className="ai-chat-eyebrow">
              STOCK RESEARCH WORKSPACE
            </span>

            <h1>AI Research Assistant</h1>

            <p>
              Ask questions, explore hypotheses and understand your research.
            </p>
          </div>

          <span className="ai-chat-version">BETA</span>
        </header>

        {error && (
          <div className="ai-chat-error">
            <span>{error}</span>
            <button onClick={() => setError('')}>Dismiss</button>
          </div>
        )}

        <div className="ai-chat-conversation" ref={conversationRef}>
          {initializing ? (
            <div className="ai-chat-welcome">
              <div className="ai-chat-welcome-icon">
                <AIResearchMark />
              </div>
              <h2>Preparing your research workspace</h2>
            </div>
          ) : messages.length === 0 ? (
            <div className="ai-chat-welcome">
              <div className="ai-chat-welcome-icon">
                <AIResearchMark />
              </div>

              <span className="ai-chat-eyebrow">
                YOUR RESEARCH COMPANION
              </span>

              <h2>What would you like to investigate?</h2>

              <p>
                Ask about market concepts, statistics, existing experiments
                or a research hypothesis. I’ll help clarify the question
                before suggesting a research workflow.
              </p>

              <div className="ai-chat-suggestions">
                {[
                  'Explain how RSI works and its limitations.',
                  'Does delivery volume improve returns after an oversold signal?',
                  'How should I avoid look-ahead bias in a backtest?'
                ].map((suggestion) => (
                  <button
                    key={suggestion}
                    onClick={() => setInput(suggestion)}
                  >
                    {suggestion}
                    <span>↗</span>
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="ai-chat-message-list">
              {messages.map((message) => {
                const metadata = message.metadata || {}
                const runStatus = metadata.agent_run_id
                  ? runStatuses[metadata.agent_run_id]?.run?.status
                  : null

                return (
                  <article
                    key={message.id}
                    className={`ai-chat-message ${message.role === 'user' ? 'user' : 'assistant'
                      }`}
                  >
                    <div className="ai-chat-avatar">
                      {message.role === 'user' ? 'YOU' : 'AI'}
                    </div>

                    <div className="ai-chat-message-body">
                      <div className="ai-chat-message-label">
                        {message.role === 'user'
                          ? 'You'
                          : 'Research Assistant'}
                      </div>

                      {message.role === 'user' ? (
                        <div className="ai-chat-message-content">
                          {message.content}
                        </div>
                      ) : (
                        <>
                          <ProposalCard
                            message={message}
                            busy={actionBusy}
                            runStatuses={runStatuses}
                            sessionId={activeSessionId}
                            onRefreshMessages={loadMessages}
                            isLatestCampaignProposal={
                              message.id === latestCampaignProposal?.id
                            }
                            onApprove={handleApprove}
                            onReject={handleReject}
                            onStopCampaign={handleStopCampaign}
                            onRefresh={refreshRunStatus}
                          />

                          {runStatus && (
                            <div className="ai-proposal-success">
                              Current execution status: <strong>{runStatus}</strong>
                            </div>
                          )}
                        </>
                      )}
                    </div>
                  </article>
                )
              })}

              {loading && (
                <div className="ai-chat-thinking">
                  <span />
                  <span />
                  <span />
                  <small>Thinking through your question</small>
                </div>
              )}
            </div>
          )}
        </div>

        <div className="ai-chat-composer-area">
          <form className="ai-chat-composer" onSubmit={handleSend}>
            <textarea
              ref={inputRef}
              value={input}
              onChange={(event) => {
                const nextValue = event.target.value

                if (nextValue.trim() !== input.trim()) {
                  pendingMessageIdRef.current = null
                }

                setInput(nextValue)
              }}
              onKeyDown={(event) => {
                if (
                  event.key === 'Enter' &&
                  !event.shiftKey &&
                  !event.nativeEvent.isComposing
                ) {
                  event.preventDefault()
                  event.currentTarget.form.requestSubmit()
                }
              }}
              placeholder="Ask a research question..."
              rows={2}
              maxLength={4000}
              disabled={initializing || loading || actionBusy}
            />

            <div className="ai-chat-composer-bottom">
              <div className="ai-campaign-mode">
                <label htmlFor="campaign-mode">Campaign mode</label>
                <select
                  id="campaign-mode"
                  value={campaignMode}
                  onChange={(event) => {
                    pendingMessageIdRef.current = null
                    setCampaignMode(event.target.value)
                  }}
                  disabled={loading || actionBusy}
                >
                  <option value="auto">Auto — up to 3 experiments</option>
                  <option value="semi_auto">Semi-auto — approve each experiment</option>
                </select>
              </div>

              <span>Enter to send · Shift + Enter for a new line</span>

              <button
                type="submit"
                disabled={
                  !input.trim() ||
                  loading ||
                  initializing ||
                  actionBusy
                }
              >
                {loading ? 'Thinking…' : 'Send'}
                <span>↑</span>
              </button>
            </div>
          </form>

          <p className="ai-chat-disclaimer">
            Research calculations and experiment results must come from
            the deterministic Python engine. Live web search is not
            connected yet.
          </p>
        </div>
      </main>
    </section>
  )
}


