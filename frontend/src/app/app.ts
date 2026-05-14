import {
  AfterViewChecked,
  Component,
  ElementRef,
  OnDestroy,
  ViewChild,
  inject,
} from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpClient } from '@angular/common/http';

export interface LogEntry {
  id: number;
  timestamp: string;
  node: string;
  message: string;
  level: 'info' | 'error' | 'success';
  screenshot_url?: string;
  isSeparator?: boolean;
  separatorText?: string;
}

export interface Screenshot {
  url: string;
  label: string;
  isError: boolean;
}

const NODE_BADGE: Record<string, string> = {
  explore_dom: 'badge--blue',
  generate_test: 'badge--purple',
  execute_test: 'badge--orange',
  analyze_failure: 'badge--red',
  fix_test: 'badge--yellow',
};

@Component({
  selector: 'app-root',
  imports: [CommonModule, FormsModule],
  templateUrl: './app.html',
  styleUrl: './app.css',
})
export class App implements AfterViewChecked, OnDestroy {
  private http = inject(HttpClient);
  private es: EventSource | null = null;
  private counter = 0;
  private prevNode = '';
  private healingCount = 0;
  private runId = '';
  private shouldScroll = false;

  url = '';
  description = '';
  isRunning = false;
  currentNode = '';
  runResult: 'passed' | 'failed' | null = null;
  logs: LogEntry[] = [];
  screenshots: Screenshot[] = [];
  modalUrl: string | null = null;

  @ViewChild('logsEl') logsEl!: ElementRef<HTMLDivElement>;

  ngAfterViewChecked(): void {
    if (this.shouldScroll && this.logsEl) {
      const el = this.logsEl.nativeElement;
      el.scrollTop = el.scrollHeight;
      this.shouldScroll = false;
    }
  }

  ngOnDestroy(): void {
    this.closeEs();
  }

  private closeEs(): void {
    this.es?.close();
    this.es = null;
  }

  private push(entry: Omit<LogEntry, 'id'>): void {
    this.logs.push({ id: this.counter++, ...entry });
    this.shouldScroll = true;
  }

  runTest(): void {
    if (!this.url || !this.description || this.isRunning) return;

    this.isRunning = true;
    this.runResult = null;
    this.logs = [];
    this.screenshots = [];
    this.currentNode = '';
    this.prevNode = '';
    this.healingCount = 0;
    this.counter = 0;
    this.closeEs();

    this.http
      .post<{ run_id: string }>('/run', { url: this.url, description: this.description })
      .subscribe({
        next: ({ run_id }) => {
          this.runId = run_id;
          this.openStream(run_id);
        },
        error: (err) => {
          this.push({
            timestamp: new Date().toISOString(),
            node: 'client',
            message: `Failed to start: ${err.message ?? 'Unknown error'}`,
            level: 'error',
          });
          this.isRunning = false;
        },
      });
  }

  private openStream(runId: string): void {
    this.es = new EventSource(`/run/${runId}/stream`);

    this.es.onmessage = (ev) => {
      try {
        this.handleEvent(JSON.parse(ev.data), runId);
      } catch {
        // ignore parse errors
      }
    };

    this.es.onerror = () => {
      if (this.isRunning) {
        this.push({
          timestamp: new Date().toISOString(),
          node: 'client',
          message: 'Stream disconnected unexpectedly',
          level: 'error',
        });
        this.isRunning = false;
        this.closeEs();
      }
    };
  }

  private handleEvent(data: any, runId: string): void {
    if (data.event === 'ping') return;

    if (data.event === 'done') {
      this.runResult = data.result;
      this.isRunning = false;
      this.currentNode = '';
      this.closeEs();
      this.fetchFinalScreenshots(runId);
      return;
    }

    const node: string = data.node ?? '';

    // Separator before each fix_test block
    if (node === 'fix_test' && this.prevNode !== 'fix_test') {
      this.healingCount++;
      this.push({
        timestamp: data.timestamp ?? '',
        node: '',
        message: '',
        level: 'info',
        isSeparator: true,
        separatorText: `Self-healing attempt ${this.healingCount}`,
      });
    }

    this.prevNode = node;
    this.currentNode = node;

    this.push({
      timestamp: data.timestamp ?? '',
      node,
      message: data.message ?? '',
      level: data.level ?? 'info',
      screenshot_url: data.screenshot_url,
    });

    if (data.screenshot_url) {
      this.addScreenshot(data.screenshot_url, data.level === 'error');
    }
  }

  private addScreenshot(url: string, isError: boolean): void {
    if (this.screenshots.find((s) => s.url === url)) return;
    const filename = url.split('/').pop() ?? url;
    const label = filename.replace('.png', '').replace(/_/g, ' ');
    this.screenshots.push({ url, label, isError });
  }

  private fetchFinalScreenshots(runId: string): void {
    this.http.get<any>(`/run/${runId}/result`).subscribe({
      next: (result) => {
        const seen = new Set(this.screenshots.map((s) => s.url));
        for (const url of result.screenshots ?? []) {
          if (!seen.has(url)) {
            const filename = url.split('/').pop() ?? url;
            const label = filename.replace('.png', '').replace(/_/g, ' ');
            this.screenshots.push({ url, label, isError: false });
          }
        }
      },
      error: () => {},
    });
  }

  badgeClass(node: string): string {
    return NODE_BADGE[node] ?? 'badge--gray';
  }

  formatTime(ts: string): string {
    if (!ts) return '';
    try {
      return new Date(ts).toLocaleTimeString('en-US', { hour12: false });
    } catch {
      return ts;
    }
  }

  trackById(_: number, entry: LogEntry): number {
    return entry.id;
  }

  openModal(url: string): void {
    this.modalUrl = url;
  }

  closeModal(): void {
    this.modalUrl = null;
  }
}
