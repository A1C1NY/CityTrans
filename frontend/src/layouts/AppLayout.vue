<template>
  <div class="layout">
    <aside class="sidebar">
      <div class="brand">
        <span class="brand-mark">
          <AppIcon name="bus" :size="19" />
        </span>
        <span class="brand-text">
          <strong>CityTrans</strong>
          <small>公交站点与线路查询分析系统</small>
        </span>
      </div>

      <nav class="nav">
        <p class="nav-group">查询</p>
        <router-link
          v-for="item in primaryNav"
          :key="item.name"
          :to="{ name: item.name }"
          class="nav-item"
          active-class="is-active"
        >
          <AppIcon :name="item.icon" :size="17" />
          <span>{{ item.label }}</span>
        </router-link>

        <template v-if="analystNav.length">
          <p class="nav-group">分析</p>
          <router-link
            v-for="item in analystNav"
            :key="item.name"
            :to="{ name: item.name }"
            class="nav-item"
            active-class="is-active"
          >
            <AppIcon :name="item.icon" :size="17" />
            <span>{{ item.label }}</span>
          </router-link>
        </template>

        <template v-if="adminNav.length">
          <p class="nav-group">管理</p>
          <router-link
            v-for="item in adminNav"
            :key="item.name"
            :to="{ name: item.name }"
            class="nav-item"
            active-class="is-active"
          >
            <AppIcon :name="item.icon" :size="17" />
            <span>{{ item.label }}</span>
          </router-link>
        </template>
      </nav>

      <div class="sidebar-footer">
        <div class="user-card">
          <button
            class="user-card-main"
            type="button"
            title="查看账号信息"
            @click="openProfile"
          >
            <span class="avatar">{{ initial }}</span>
            <span class="user-meta">
              <strong>{{ user.username }}</strong>
              <small>{{ roleLabel }}</small>
            </span>
            <AppIcon name="chevron" :size="14" class="user-chevron" />
          </button>
          <button class="icon-btn" title="退出登录" @click="handleLogout">
            <AppIcon name="logout" :size="16" />
          </button>
        </div>
      </div>
    </aside>

    <main class="main">
      <router-view />
    </main>

    <BaseModal :visible="profile.visible" @close="closeProfile">
      <template #header>
        <h2 class="profile-title">账号信息</h2>
      </template>

      <div class="profile-body">
        <section class="profile-summary">
          <span class="avatar avatar-lg">{{ initial }}</span>
          <div class="profile-identity">
            <strong>{{ user.username }}</strong>
            <span class="role-badge">{{ roleLabel }}</span>
          </div>
        </section>

        <dl class="profile-meta">
          <div>
            <dt>用户 ID</dt>
            <dd>{{ user.id || '—' }}</dd>
          </div>
          <div>
            <dt>账号状态</dt>
            <dd>{{ user.is_active === false ? '已停用' : '正常' }}</dd>
          </div>
          <div>
            <dt>注册时间</dt>
            <dd>{{ formatDate(user.created_at) }}</dd>
          </div>
        </dl>

        <form class="profile-form" @submit.prevent="saveUsername">
          <h3>修改用户名</h3>
          <label class="field">
            <span class="field-label">用户名</span>
            <input
              v-model.trim="profile.username"
              class="input"
              type="text"
              autocomplete="username"
              placeholder="3-64 个字符"
              minlength="3"
              maxlength="64"
              required
            />
          </label>
          <div class="form-actions">
            <button
              class="btn btn-primary btn-sm"
              type="submit"
              :disabled="profile.savingUsername"
            >
              <span v-if="profile.savingUsername" class="spinner spinner-light" />
              {{ profile.savingUsername ? '保存中…' : '保存用户名' }}
            </button>
          </div>
        </form>

        <form class="profile-form" @submit.prevent="savePassword">
          <h3>修改密码</h3>
          <label class="field">
            <span class="field-label">当前密码</span>
            <input
              v-model="profile.currentPassword"
              class="input"
              type="password"
              autocomplete="current-password"
              placeholder="请输入当前密码"
              required
            />
          </label>
          <label class="field">
            <span class="field-label">新密码</span>
            <input
              v-model="profile.newPassword"
              class="input"
              type="password"
              autocomplete="new-password"
              placeholder="8-128 个字符"
              minlength="8"
              maxlength="128"
              required
            />
          </label>
          <label class="field">
            <span class="field-label">确认新密码</span>
            <input
              v-model="profile.confirmPassword"
              class="input"
              type="password"
              autocomplete="new-password"
              placeholder="再次输入新密码"
              minlength="8"
              maxlength="128"
              required
            />
          </label>
          <div class="form-actions">
            <button
              class="btn btn-primary btn-sm"
              type="submit"
              :disabled="profile.savingPassword"
            >
              <span v-if="profile.savingPassword" class="spinner spinner-light" />
              {{ profile.savingPassword ? '更新中…' : '更新密码' }}
            </button>
          </div>
        </form>
      </div>
    </BaseModal>
  </div>
</template>

<script>
import AppIcon from '../components/AppIcon.vue';
import BaseModal from '../components/BaseModal.vue';
import {
  authState,
  changePassword,
  logout,
  roleName,
  updateProfile,
  isAnalyst,
  isAdmin
} from '../stores/auth';
import { resetFavorites } from '../stores/favorites';
import { notify } from '../stores/toast';

export default {
  name: 'AppLayout',
  components: { AppIcon, BaseModal },
  data() {
    return {
      primaryNav: [
        { name: 'search', label: '站点搜索', icon: 'search' },
        { name: 'favorites', label: '我的收藏', icon: 'star' },
        { name: 'trip', label: '出行助手', icon: 'map' }
      ],
      profile: {
        visible: false,
        username: '',
        currentPassword: '',
        newPassword: '',
        confirmPassword: '',
        savingUsername: false,
        savingPassword: false
      }
    };
  },
  computed: {
    user() {
      return authState.user || { username: '', role: '' };
    },
    initial() {
      return (this.user.username || '?').slice(0, 1).toUpperCase();
    },
    roleLabel() {
      return roleName(this.user.role);
    },
    analystNav() {
      if (!isAnalyst()) return [];
      return [
        { name: 'heatmap', label: '密度热力图', icon: 'flame' },
        { name: 'analytics', label: '访问统计', icon: 'chart' },
        { name: 'line-quality', label: '线网质量', icon: 'route' }
      ];
    },
    adminNav() {
      if (!isAdmin()) return [];
      return [
        { name: 'admin', label: '用户管理', icon: 'users' },
        { name: 'ingestion', label: '导入记录', icon: 'database' }
      ];
    }
  },
  methods: {
    openProfile() {
      this.profile = {
        visible: true,
        username: this.user.username || '',
        currentPassword: '',
        newPassword: '',
        confirmPassword: '',
        savingUsername: false,
        savingPassword: false
      };
    },
    closeProfile() {
      this.profile.visible = false;
      this.clearPasswordFields();
    },
    clearPasswordFields() {
      this.profile.currentPassword = '';
      this.profile.newPassword = '';
      this.profile.confirmPassword = '';
    },
    formatDate(value) {
      if (!value) return '—';
      return new Date(value).toLocaleString('zh-CN');
    },
    async saveUsername() {
      if (this.profile.savingUsername) return;
      const username = this.profile.username.trim();
      if (username.length < 3 || username.length > 64) {
        notify('用户名需为 3-64 个字符', 'error');
        return;
      }
      if (username === this.user.username) {
        notify('用户名未做修改', 'info');
        return;
      }
      this.profile.savingUsername = true;
      try {
        await updateProfile(username);
        this.profile.username = this.user.username;
        notify('用户名修改成功', 'success');
      } catch (error) {
        // 请求错误已由 API 客户端提示。
      } finally {
        this.profile.savingUsername = false;
      }
    },
    async savePassword() {
      if (this.profile.savingPassword) return;
      if (!this.profile.currentPassword) {
        notify('请输入当前密码', 'error');
        return;
      }
      if (
        this.profile.newPassword.length < 8 ||
        this.profile.newPassword.length > 128
      ) {
        notify('新密码需为 8-128 个字符', 'error');
        return;
      }
      if (this.profile.newPassword !== this.profile.confirmPassword) {
        notify('两次输入的新密码不一致', 'error');
        return;
      }
      this.profile.savingPassword = true;
      try {
        await changePassword(this.profile.currentPassword, this.profile.newPassword);
        this.clearPasswordFields();
        notify('密码修改成功', 'success');
      } catch (error) {
        // 请求错误已由 API 客户端提示。
      } finally {
        this.profile.savingPassword = false;
      }
    },
    handleLogout() {
      logout();
      resetFavorites();
      this.$router.push({ name: 'login' });
    }
  }
};
</script>

<style scoped>
.layout {
  display: flex;
  height: 100vh;
  background: var(--ink-50);
}

/* 侧边栏：白色为主，无圆角 */
.sidebar {
  width: var(--sidebar-width);
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  background: var(--white);
  border-right: 1px solid var(--ink-200);
}

.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  height: var(--header-height);
  padding: 0 18px;
  border-bottom: 1px solid var(--ink-200);
}

.brand-mark {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  border-radius: var(--radius-sm);
  background: var(--blue-600);
  color: var(--white);
}

.brand-text {
  display: flex;
  flex-direction: column;
  line-height: 1.25;
}

.brand-text strong {
  font-size: 14px;
  font-weight: 600;
  color: var(--ink-900);
}

.brand-text small {
  font-size: 10.5px;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: var(--ink-400);
}

.nav {
  flex: 1;
  padding: 14px 10px;
  overflow-y: auto;
}

.nav-group {
  padding: 12px 10px 6px;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--ink-400);
}

.nav-group:first-child {
  padding-top: 2px;
}

.nav-item {
  display: flex;
  align-items: center;
  gap: 10px;
  height: 38px;
  padding: 0 10px;
  margin-bottom: 2px;
  border-radius: var(--radius-sm);
  color: var(--ink-600);
  font-size: 13.5px;
  font-weight: 500;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.nav-item:hover {
  background: var(--ink-50);
  color: var(--ink-900);
}

.nav-item.is-active {
  background: var(--blue-50);
  color: var(--blue-700);
}

.sidebar-footer {
  padding: 12px;
  border-top: 1px solid var(--ink-200);
}

.user-card {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px;
  border-radius: var(--radius-sm);
  background: var(--ink-50);
  transition: background-color 0.15s ease;
}

.user-card:hover {
  background: var(--ink-100);
}

.user-card-main {
  display: flex;
  align-items: center;
  gap: 9px;
  flex: 1;
  min-width: 0;
  padding: 2px;
  border: none;
  border-radius: var(--radius-xs);
  background: transparent;
  font-family: inherit;
  text-align: left;
  cursor: pointer;
}

.user-card-main:focus-visible {
  outline: 2px solid var(--blue-500);
  outline-offset: 1px;
}

.user-chevron {
  flex-shrink: 0;
  color: var(--ink-400);
}

.avatar {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  flex-shrink: 0;
  border-radius: 50%;
  background: var(--blue-100);
  color: var(--blue-700);
  font-size: 12.5px;
  font-weight: 600;
}

.avatar-lg {
  width: 48px;
  height: 48px;
  font-size: 19px;
}

.user-meta {
  display: flex;
  flex-direction: column;
  min-width: 0;
  flex: 1;
  line-height: 1.3;
}

.user-meta strong {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--ink-800);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.user-meta small {
  font-size: 11px;
  color: var(--ink-500);
}

.icon-btn {
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  border: none;
  border-radius: var(--radius-xs);
  background: transparent;
  color: var(--ink-500);
  cursor: pointer;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.icon-btn:hover {
  background: var(--white);
  color: var(--danger);
}

.profile-title {
  font-size: 16px;
  font-weight: 600;
  color: var(--ink-900);
}

.profile-subtitle {
  margin-top: 2px;
  font-size: 12.5px;
  color: var(--ink-500);
}

.profile-body {
  display: flex;
  flex-direction: column;
  gap: 18px;
  padding: 18px;
}

.profile-summary {
  display: flex;
  align-items: center;
  gap: 14px;
}

.profile-identity {
  display: flex;
  flex-direction: column;
  gap: 5px;
  min-width: 0;
}

.profile-identity strong {
  font-size: 17px;
  font-weight: 600;
  color: var(--ink-900);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.role-badge {
  align-self: flex-start;
  padding: 2px 9px;
  border-radius: 999px;
  background: var(--blue-50);
  color: var(--blue-700);
  font-size: 11.5px;
  font-weight: 500;
}

.profile-meta {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  margin: 0;
  padding: 12px 14px;
  border-radius: var(--radius-sm);
  background: var(--ink-50);
}

.profile-meta dt {
  font-size: 11.5px;
  color: var(--ink-500);
}

.profile-meta dd {
  margin: 4px 0 0;
  font-size: 13px;
  font-weight: 500;
  color: var(--ink-800);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.profile-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding-top: 16px;
  border-top: 1px solid var(--ink-200);
}

.profile-form h3 {
  margin: 0;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--ink-800);
}

.form-actions {
  display: flex;
  justify-content: flex-end;
}

.spinner-light {
  border-color: rgba(255, 255, 255, 0.4);
  border-top-color: var(--white);
}

@media (max-width: 520px) {
  .profile-meta {
    grid-template-columns: 1fr;
  }
}

.main {
  flex: 1;
  min-width: 0;
  overflow-y: auto;
  padding: 24px 28px 32px;
}

@media (max-width: 900px) {
  .layout {
    flex-direction: column;
    height: auto;
    min-height: 100vh;
  }

  .sidebar {
    width: 100%;
    border-right: none;
    border-bottom: 1px solid var(--ink-200);
  }

  .nav {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
    padding: 10px;
  }

  .nav-group {
    display: none;
  }

  .nav-item {
    margin-bottom: 0;
  }

  .sidebar-footer {
    display: none;
  }

  .main {
    padding: 16px;
  }
}
</style>
