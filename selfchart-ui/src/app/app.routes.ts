import { Routes } from '@angular/router';
import { authGuard } from './auth/auth.guard';
import { LoginPage } from './auth/login-page';
import { latestConversation } from './conversations/latest-conversation.guard';
import { Shell } from './shell';

export const routes: Routes = [
  { path: 'login', component: LoginPage, title: 'titles.login' },
  {
    path: '',
    component: Shell,
    canActivate: [authGuard],
    children: [
      { path: '', pathMatch: 'full', redirectTo: 'home' },
      {
        path: 'home',
        loadComponent: () => import('./home/home-page').then((m) => m.HomePage),
        title: 'titles.home',
      },
      {
        path: 'analyses',
        loadComponent: () => import('./analyses/analyses-page').then((m) => m.AnalysesPage),
        title: 'titles.analyses',
      },
      {
        path: 'blood-pressure',
        loadComponent: () =>
          import('./blood-pressure/blood-pressure-page').then((m) => m.BloodPressurePage),
        title: 'titles.bloodPressure',
      },
      {
        path: 'trainings',
        loadComponent: () => import('./trainings/trainings-page').then((m) => m.TrainingsPage),
        title: 'titles.trainings',
      },
      {
        path: 'conversations',
        pathMatch: 'full',
        canActivate: [latestConversation],
        children: [],
      },
      {
        path: 'conversations/:id',
        loadComponent: () =>
          import('./conversations/conversations-page').then((m) => m.ConversationsPage),
        title: 'titles.conversations',
      },
      {
        path: 'reports',
        loadComponent: () => import('./reports/reports-page').then((m) => m.ReportsPage),
        title: 'titles.reports',
      },
      {
        path: 'memory',
        loadComponent: () => import('./memory/memory-page').then((m) => m.MemoryPage),
        title: 'titles.memory',
      },
      {
        path: 'settings',
        loadComponent: () => import('./settings/settings-page').then((m) => m.SettingsPage),
        title: 'titles.settings',
      },
    ],
  },
  { path: '**', redirectTo: '' },
];
