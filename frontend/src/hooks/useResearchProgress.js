
import { useEffect, useState } from 'react'

const INITIAL_RUN_PROGRESS = {
  status: null,
  progress: 0,
  stage: '',
  error: null,
}

const INITIAL_CAMPAIGN_PROGRESS = {
  status: null,
  campaignProgress: 0,
  completedExperiments: 0,
  maxExperiments: 3,
  currentIteration: null,
  experimentProgress: 0,
  experimentStage: '',
  campaignStage: '',
  nextAction: null,
  error: null,
}

export function useAgentRunProgress(
  apiBaseUrl,
  runId,
  enabled = true
) {
  const [progress, setProgress] = useState(
    INITIAL_RUN_PROGRESS
  )

  useEffect(() => {
    if (!enabled || !apiBaseUrl || !runId) {
      return undefined
    }

    const source = new EventSource(
      `${apiBaseUrl}/research/jobs/${runId}/stream`
    )

    source.addEventListener('progress', (event) => {
      try {
        const job = JSON.parse(event.data)

        setProgress({
          status: job.status ?? null,
          progress: job.progress ?? 0,
          stage: job.stage ?? '',
          error: job.error ?? null,
        })

        if (
          job.status === 'COMPLETED' ||
          job.status === 'FAILED' ||
          job.status === 'CANCELLED'
        ) {
          source.close()
        }
      } catch (error) {
        console.error(
          'Invalid research progress event:',
          error
        )

        setProgress((previous) => ({
          ...previous,
          error: 'Invalid progress update received.',
        }))

        source.close()
      }
    })

    source.addEventListener('error', (event) => {
      if (event.data) {
        try {
          const payload = JSON.parse(event.data)

          setProgress((previous) => ({
            ...previous,
            error: payload.error || 'Progress stream error.',
          }))
        } catch {
          // Native EventSource errors are handled by onerror.
        }
      }
    })

    source.onerror = () => {
      // EventSource reconnects automatically unless explicitly closed.
      setProgress((previous) => {
        if (
          previous.status === 'COMPLETED' ||
          previous.status === 'FAILED' ||
          previous.status === 'CANCELLED'
        ) {
          return previous
        }

        return {
          ...previous,
          error: 'Progress connection interrupted. Reconnecting...',
        }
      })
    }

    return () => {
      source.close()
    }
  }, [apiBaseUrl, runId, enabled])

  return progress
}


export function useAutoCampaignProgress(
  apiBaseUrl,
  sessionId,
  campaignId,
  enabled = true
) {
  const [progress, setProgress] = useState(
    INITIAL_CAMPAIGN_PROGRESS
  )

  useEffect(() => {
    if (
      !enabled ||
      !apiBaseUrl ||
      !sessionId ||
      !campaignId
    ) {
      return undefined
    }

    const source = new EventSource(
      `${apiBaseUrl}/ai-research/sessions/${sessionId}/campaigns/${campaignId}/stream`
    )

    source.addEventListener(
      'campaign_progress',
      (event) => {
        try {
          const payload = JSON.parse(event.data)

          setProgress({
            status: payload.status ?? null,
            campaignProgress: payload.campaign_progress ?? 0,
            completedExperiments:
              payload.completed_experiments ?? 0,
            maxExperiments: payload.max_experiments ?? 3,
            currentIteration:
              payload.current_iteration ?? null,
            experimentProgress:
              payload.current_experiment_progress ?? 0,
            experimentStage:
              payload.current_experiment_stage ?? '',
            campaignStage:
              payload.campaign_stage ?? '',
            nextAction: payload.next_action ?? null,
            error: null,
          })

          if (
            [
              'completed',
              'failed',
              'stopped',
              'paused',
            ].includes(payload.status)
          ) {
            source.close()
          }
        } catch (error) {
          console.error(
            'Invalid campaign progress event:',
            error
          )

          setProgress((previous) => ({
            ...previous,
            error: 'Invalid campaign progress update.',
          }))

          source.close()
        }
      }
    )

    source.addEventListener('error', (event) => {
      if (event.data) {
        try {
          const payload = JSON.parse(event.data)

          setProgress((previous) => ({
            ...previous,
            error: payload.error || 'Campaign stream error.',
          }))
        } catch {
          // Native EventSource errors are handled by onerror.
        }
      }
    })

    source.onerror = () => {
      setProgress((previous) => {
        if (
          [
            'completed',
            'failed',
            'stopped',
            'paused',
          ].includes(previous.status)
        ) {
          return previous
        }

        return {
          ...previous,
          error: 'Campaign connection interrupted. Reconnecting...',
        }
      })
    }

    return () => {
      source.close()
    }
  }, [
    apiBaseUrl,
    sessionId,
    campaignId,
    enabled,
  ])

  return progress
}
