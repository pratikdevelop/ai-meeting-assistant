import {
  Service,
  inject,
  signal,
} from '@angular/core';

import {
  Api,
  Meeting,
  TranscriptInput,
} from '../api/api';

@Service()
export class Session {
  private readonly api = inject(Api);

  readonly currentMeeting = signal<Meeting | null>(null);
  readonly meetings = signal<Meeting[]>([]);
  readonly isMeetingActive = signal(false);

  async startMeeting(title = 'AI Voice Meeting'): Promise<Meeting> {
    const meeting = await this.api.createMeeting(title);

    this.currentMeeting.set(meeting);
    this.isMeetingActive.set(true);

    return meeting;
  }

  async endMeeting(): Promise<void> {
    const meeting = this.currentMeeting();

    if (!meeting) {
      return;
    }

    const ended = await this.api.endMeeting(meeting.id);
    const completed: Meeting = {
      ...meeting,
      status: ended.status,
      endedAt: ended.endedAt,
    };

    this.currentMeeting.set(null);
    this.isMeetingActive.set(false);
    this.meetings.update((meetings) => [
      completed,
      ...meetings.filter((item) => item.id !== completed.id),
    ]);

    // Report generation is deliberately separate from meeting completion.
    // A provider outage must not roll back an already-completed meeting.
    try {
      await this.api.generateMeetingInsights(meeting.id);
      console.log('Meeting insights generated:', meeting.id);
    } catch (error) {
      console.error(
        'Meeting ended, but insight generation did not complete:',
        error,
      );
    }
  }

  clearSession(): void {
    this.currentMeeting.set(null);
    this.isMeetingActive.set(false);
  }

  async saveTranscript(messages: TranscriptInput[]): Promise<void> {
    const meeting = this.currentMeeting();

    if (!meeting) {
      return;
    }

    await this.saveTranscriptForMeeting(meeting.id, messages);
  }

  async saveTranscriptForMeeting(
    meetingId: string,
    messages: TranscriptInput[],
  ): Promise<void> {
    await this.api.saveTranscript(meetingId, messages);
  }
}
