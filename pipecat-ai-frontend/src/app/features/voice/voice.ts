import {
  Component,
  effect,
  inject,
  signal,
  OnDestroy,
} from '@angular/core';

import { TranscriptInput } from '../../core/api/api';
import { Pipecat } from '../../core/pipecat';
import { Session } from '../../core/state/session';

type TranscriptSaveStatus = 'idle' | 'saving' | 'saved' | 'error';

@Component({
  selector: 'app-voice',
  imports: [],
  templateUrl: './voice.html',
})
export class Voice implements OnDestroy {
  readonly pipecat = inject(Pipecat);
  readonly session = inject(Session);

  readonly transcriptSaveStatus = signal<TranscriptSaveStatus>('idle');
  readonly transcriptSaveError = signal<string | null>(null);
  readonly isEnding = signal(false);

  private isStarting = false;
  private pendingAutosaveTimer: ReturnType<typeof setTimeout> | undefined;
  private lastAutosavedSignature: string | null = null;
  private pendingAutosaveSignature: string | null = null;
  private transcriptSaveQueue: Promise<void> = Promise.resolve();

  currentTime = signal<string>(
    new Date().toLocaleTimeString([], {
      hour: '2-digit',
      minute: '2-digit',
    }),
  );

  private timeInterval: ReturnType<typeof setInterval>;

  constructor() {
    this.timeInterval = setInterval(() => {
      this.currentTime.set(
        new Date().toLocaleTimeString([], {
          hour: '2-digit',
          minute: '2-digit',
        }),
      );
    }, 30000);

    // Persist completed utterances automatically. A debounced full snapshot
    // means a failed earlier save is retried alongside the next utterance.
    effect((onCleanup) => {
      const meeting = this.session.currentMeeting();
      const finalMessages = this.pipecat
        .messages()
        .filter((message) => message.final && message.text.trim());

      if (!meeting || finalMessages.length === 0) {
        return;
      }

      const signature = [
        meeting.id,
        ...finalMessages.map((message) => message.id + ':' + message.text),
      ].join('|');

      if (
        signature === this.lastAutosavedSignature ||
        signature === this.pendingAutosaveSignature
      ) {
        return;
      }

      const payload = finalMessages.map((message) =>
        this.toTranscriptInput(message),
      );

      const timer = setTimeout(() => {
        this.pendingAutosaveSignature = signature;
        this.transcriptSaveStatus.set('saving');
        this.transcriptSaveError.set(null);

        void this.enqueueTranscriptSave(meeting.id, payload)
          .then(() => {
            this.lastAutosavedSignature = signature;
            this.transcriptSaveStatus.set('saved');
          })
          .catch((error: unknown) => {
            console.error('Transcript autosave failed:', error);
            this.transcriptSaveStatus.set('error');
            this.transcriptSaveError.set(
              'A transcript update could not be saved. The next autosave or End action will retry it.',
            );
          })
          .finally(() => {
            if (this.pendingAutosaveSignature === signature) {
              this.pendingAutosaveSignature = null;
            }
          });
      }, 800);

      this.pendingAutosaveTimer = timer;

      onCleanup(() => {
        clearTimeout(timer);
        if (this.pendingAutosaveTimer === timer) {
          this.pendingAutosaveTimer = undefined;
        }
      });
    });
  }

  ngOnDestroy(): void {
    clearInterval(this.timeInterval);
    if (this.pendingAutosaveTimer) {
      clearTimeout(this.pendingAutosaveTimer);
    }
  }

  private toTranscriptInput(message: {
    id: string;
    role: 'user' | 'assistant';
    text: string;
    timestamp: Date;
  }): TranscriptInput {
    return {
      id: message.id,
      role: message.role,
      text: message.text,
      timestamp: message.timestamp.toISOString(),
    };
  }

  private enqueueTranscriptSave(
    meetingId: string,
    messages: TranscriptInput[],
  ): Promise<void> {
    // Serialize writes so an older snapshot cannot overwrite a newer one.
    this.transcriptSaveQueue = this.transcriptSaveQueue
      .catch(() => undefined)
      .then(() => this.session.saveTranscriptForMeeting(meetingId, messages));

    return this.transcriptSaveQueue;
  }

  async startConversation(): Promise<void> {
    const state = this.pipecat.connectionState();

    if (
      this.isStarting ||
      state === 'connecting' ||
      state === 'connected' ||
      state === 'ready' ||
      state === 'disconnecting'
    ) {
      console.warn('Conversation is already starting or active.');
      return;
    }

    this.isStarting = true;

    try {
      // Do not carry messages from a previous meeting into a new meeting.
      this.pipecat.clearMessages();

      const meeting = await this.session.startMeeting('AI Voice Meeting');
      this.lastAutosavedSignature = null;
      this.pendingAutosaveSignature = null;
      this.transcriptSaveStatus.set('idle');
      this.transcriptSaveError.set(null);

      console.log('Meeting created:', meeting);
      await this.pipecat.connect();
      console.log('Pipecat connected');
    } catch (error) {
      console.error('Failed to start conversation:', error);
      this.session.clearSession();

      try {
        await this.pipecat.disconnect();
      } catch {
        // Ignore disconnect errors during startup failure.
      }
    } finally {
      this.isStarting = false;
    }
  }

  async endConversation(): Promise<void> {
    if (this.isEnding()) {
      return;
    }

    const meeting = this.session.currentMeeting();
    if (!meeting) {
      return;
    }

    this.isEnding.set(true);
    let transcriptSaved = false;

    try {
      // Cancel any pending debounce and flush the complete final transcript.
      if (this.pendingAutosaveTimer) {
        clearTimeout(this.pendingAutosaveTimer);
        this.pendingAutosaveTimer = undefined;
      }

      const transcript = this.pipecat
        .messages()
        // Include the current partial utterance too if the user ends
        // the meeting before the final speech-recognition event arrives.
        .filter((message) => message.text.trim())
        .map((message) => this.toTranscriptInput(message));

      this.transcriptSaveStatus.set('saving');
      this.transcriptSaveError.set(null);

      await this.enqueueTranscriptSave(meeting.id, transcript);
      transcriptSaved = true;
      this.transcriptSaveStatus.set('saved');

      // Do not end the meeting until the final transcript flush succeeds.
      await this.pipecat.disconnect();
      await this.session.endMeeting();

      console.log('Meeting ended');
    } catch (error) {
      console.error('Failed to save or end conversation:', error);
      this.transcriptSaveStatus.set(transcriptSaved ? 'saved' : 'error');
      this.transcriptSaveError.set(
        transcriptSaved
          ? 'Transcript saved, but the meeting could not be marked completed. Retry End.'
          : 'Could not save the complete transcript. The meeting is still active; retry End when the backend is available.',
      );
    } finally {
      this.isEnding.set(false);
    }
  }

  async toggleMicrophone(): Promise<void> {
    try {
      await this.pipecat.toggleMicrophone();
    } catch (error) {
      console.error('Microphone error:', error);
    }
  }

  clearConversation(): void {
    this.pipecat.clearMessages();
  }

  isConnected(): boolean {
    const state = this.pipecat.connectionState();
    return state === 'connected' || state === 'ready';
  }

  statusLabel(): string {
    switch (this.pipecat.connectionState()) {
      case 'connecting':
        return 'Connecting...';
      case 'connected':
        return 'Connected';
      case 'ready':
        return 'Ready';
      case 'disconnecting':
        return 'Disconnecting...';
      case 'error':
        return 'Connection Error';
      default:
        return 'Disconnected';
    }
  }
}
