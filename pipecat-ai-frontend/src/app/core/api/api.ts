import { Service } from '@angular/core';
import { MeetingData } from '../../services/meeting';

export interface Meeting {
  id: string;
  title: string;
  startedAt: string;
  endedAt?: string | null;
  summary?: string | null;
  status: string;
}

export interface TranscriptInput {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  timestamp: string;
}

export interface MeetingActionItem {
  task: string;
  assignee: string | null;
  deadline: string | null;
}

export interface MeetingInsights {
  id: string;
  meeting_id: string;
  summary: string;
  key_points: string[];
  action_items: MeetingActionItem[];
  decisions: string[];
  created_at: string;
  updated_at: string;
}

@Service()
export class Api {
  private readonly baseUrl = 'http://localhost:8000';

  async getMeetings(): Promise<Meeting[]> {
    const response = await fetch(`${this.baseUrl}/api/meetings`);

    if (!response.ok) {
      throw new Error('Failed to load meetings');
    }

    return response.json();
  }

  async createMeeting(title: string): Promise<Meeting> {
    const response = await fetch(
      `${this.baseUrl}/api/meetings?title=${encodeURIComponent(title)}`,
      { method: 'POST' },
    );

    if (!response.ok) {
      throw new Error('Failed to create meeting');
    }

    return response.json();
  }

  async endMeeting(
    meetingId: string,
  ): Promise<{ id: string; status: string; endedAt: string | null }> {
    const response = await fetch(
      `${this.baseUrl}/api/meetings/${meetingId}/end`,
      { method: 'POST' },
    );

    if (!response.ok) {
      throw new Error(`Failed to end meeting: HTTP ${response.status}`);
    }

    return response.json();
  }

  async saveTranscript(
    meetingId: string,
    messages: TranscriptInput[],
  ): Promise<void> {
    const response = await fetch(
      `${this.baseUrl}/api/meetings/${meetingId}/transcript`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(messages),
      },
    );

    if (!response.ok) {
      const body = await response.json().catch(() => null);
      throw new Error(
        body?.detail ?? `Failed to save transcript: HTTP ${response.status}`,
      );
    }
  }

  async getTranscript(
    meetingId: string,
  ): Promise<Array<{
    id: string;
    speaker: 'user' | 'assistant';
    text: string;
    timestamp: string;
  }>> {
    const response = await fetch(
      `${this.baseUrl}/api/meetings/${meetingId}/transcript`,
    );

    if (!response.ok) {
      throw new Error(
        `Failed to load transcript: HTTP ${response.status}`,
      );
    }

    return response.json();
  }

  async getMeeting(meetingId: string): Promise<MeetingData> {
    const response = await fetch(
      `${this.baseUrl}/api/meetings/${meetingId}`,
    );

    if (!response.ok) {
      throw new Error(`Failed to load meeting: HTTP ${response.status}`);
    }

    return response.json();
  }

  async getMeetingInsights(
    meetingId: string,
  ): Promise<MeetingInsights | null> {
    const response = await fetch(
      `${this.baseUrl}/api/meetings/${meetingId}/insights`,
    );

    if (response.status === 404) {
      return null;
    }

    if (!response.ok) {
      throw new Error(
        `Failed to load meeting insights: HTTP ${response.status}`,
      );
    }

    return response.json();
  }

  async generateMeetingInsights(
    meetingId: string,
  ): Promise<MeetingInsights> {
    const response = await fetch(
      `${this.baseUrl}/api/meetings/${meetingId}/insights/generate`,
      { method: 'POST' },
    );

    if (!response.ok) {
      const body = await response.json().catch(() => null);
      throw new Error(
        body?.detail ??
          `Failed to generate meeting insights: HTTP ${response.status}`,
      );
    }

    return response.json();
  }
}
