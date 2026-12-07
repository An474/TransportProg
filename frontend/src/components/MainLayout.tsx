import React, { useEffect, useState } from 'react';
import { Layout, Menu, Button, Typography, Space, Tag, theme, Modal, Form, Input, message, Badge } from 'antd';
import {
  DashboardOutlined,
  CarOutlined,
  TeamOutlined,
  SwapOutlined,
  FileTextOutlined,
  WarningOutlined,
  ToolOutlined,
  FireOutlined,
  BarChartOutlined,
  HistoryOutlined,
  CloudDownloadOutlined,
  LogoutOutlined,
  UserOutlined,
  LockOutlined,
  MenuUnfoldOutlined,
  MenuFoldOutlined,
} from '@ant-design/icons';
import { useNavigate, useLocation, Outlet } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { apiClient } from '../api/client';

const { Header, Sider, Content } = Layout;
const { Text } = Typography;

export const MainLayout: React.FC = () => {
  const [collapsed, setCollapsed] = useState(false);
  const [pwdModalOpen, setPwdModalOpen] = useState(false);
  const [pwdLoading, setPwdLoading] = useState(false);
  const [availableUpdate, setAvailableUpdate] = useState<any>(null);
  const [pwdForm] = Form.useForm();
  const { user, logout, hasRole } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const { token } = theme.useToken();
  const isAdmin = hasRole(['admin']);

  useEffect(() => {
    if (!isAdmin) return;
    let active = true;
    apiClient
      .checkUpdates(false)
      .then((res) => {
        if (active && res?.has_update) {
          setAvailableUpdate(res);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [isAdmin]);

  const handleChangePassword = async (values: { current_password: string; new_password: string }) => {
    setPwdLoading(true);
    try {
      await apiClient.changePassword(values.current_password, values.new_password);
      message.success('Пароль успешно изменен');
      setPwdModalOpen(false);
      pwdForm.resetFields();
    } catch (err: any) {
      message.error(err.response?.data?.detail || 'Не удалось сменить пароль');
    } finally {
      setPwdLoading(false);
    }
  };

  const menuItems = [
    {
      key: '/',
      icon: <DashboardOutlined />,
      label: 'Дашборд',
    },
    {
      key: '/vehicles',
      icon: <CarOutlined />,
      label: 'Автопарк',
    },
    {
      key: '/drivers',
      icon: <TeamOutlined />,
      label: 'Водители',
    },
    {
      key: '/assignments',
      icon: <SwapOutlined />,
      label: 'Пересадки и замены',
    },
    {
      key: '/waybills',
      icon: <FileTextOutlined />,
      label: 'Путевые листы',
    },
    {
      key: '/fines',
      icon: <WarningOutlined />,
      label: 'Штрафы и Служебки',
    },
    {
      key: '/maintenance',
      icon: <ToolOutlined />,
      label: 'ТО, Ремонты, Эвакуация',
    },
    {
      key: '/fuel',
      icon: <FireOutlined />,
      label: 'Учет ГСМ',
    },
    {
      key: '/reports',
      icon: <BarChartOutlined />,
      label: 'Отчеты и Выгрузка',
    },
    ...(isAdmin
      ? [
          {
            key: '/users',
            icon: <UserOutlined />,
            label: 'Пользователи',
          },
          {
            key: '/audit',
            icon: <HistoryOutlined />,
            label: 'Журнал аудита',
          },
          {
            key: '/backups',
            icon: <CloudDownloadOutlined />,
            label: availableUpdate?.has_update ? (
              <Badge dot status="success" offset={[8, 2]}>
                <span style={{ color: 'inherit' }}>Резервные копии</span>
              </Badge>
            ) : (
              'Резервные копии'
            ),
          },
        ]
      : []),
  ];

  const roleColorMap: Record<string, string> = {
    admin: 'red',
    dispatcher: 'blue',
    viewer: 'green',
  };

  const roleNameMap: Record<string, string> = {
    admin: 'Администратор',
    dispatcher: 'Диспетчер',
    viewer: 'Руководитель',
  };

  const pageTitleMap: Record<string, string> = {
    '/': 'Дашборд',
    '/vehicles': 'Автопарк',
    '/drivers': 'Водители',
    '/assignments': 'Пересадки и замены',
    '/waybills': 'Путевые листы',
    '/fines': 'Штрафы и Служебки',
    '/maintenance': 'ТО, Ремонты, Эвакуация',
    '/fuel': 'Учет ГСМ',
    '/reports': 'Отчеты и Выгрузка',
    '/users': 'Пользователи',
    '/audit': 'Журнал аудита',
    '/backups': 'Резервные копии и Обновления',
  };

  const currentPageTitle = pageTitleMap[location.pathname] || 'Информационная система';

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Sider
        collapsible
        breakpoint="lg"
        collapsedWidth={64}
        collapsed={collapsed}
        onCollapse={(value) => setCollapsed(value)}
        trigger={null}
        width={250}
        style={{
          background: '#001529',
          boxShadow: '2px 0 8px rgba(0,0,0,0.15)',
        }}
      >
        <div style={{
          height: 64,
          display: 'flex',
          alignItems: 'center',
          justifyContent: collapsed ? 'center' : 'flex-start',
          padding: '0 20px',
          background: '#002140',
          color: '#fff',
          overflow: 'hidden'
        }}>
          <CarOutlined style={{ fontSize: 24, color: '#1890ff', marginRight: collapsed ? 0 : 12 }} />
          {!collapsed && (
            <div>
              <div style={{ fontWeight: 'bold', fontSize: 16, lineHeight: 1.2 }}>ТРАНСПОРТ</div>
              <div style={{ fontSize: 10, color: 'rgba(255,255,255,0.6)' }}>Отдел логистики</div>
            </div>
          )}
        </div>

        <Menu
          theme="dark"
          mode="inline"
          selectedKeys={[location.pathname]}
          items={menuItems}
          onClick={({ key }) => navigate(key)}
          style={{ marginTop: 8 }}
        />
      </Sider>

      <Layout>
        <Header style={{
          padding: '8px 24px',
          minHeight: 64,
          height: 'auto',
          lineHeight: 'normal',
          background: token.colorBgContainer,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          flexWrap: 'wrap',
          gap: 12,
          borderBottom: '1px solid #f0f0f0',
          position: 'sticky',
          top: 0,
          zIndex: 10,
          boxShadow: '0 2px 8px rgba(0,0,0,0.06)'
        }}>
          <Space align="center">
            <Button
              type="text"
              icon={collapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
              onClick={() => setCollapsed(!collapsed)}
              style={{ fontSize: 16, width: 44, height: 44 }}
            />
            <Text strong style={{ fontSize: 16, color: '#1f2937' }}>{currentPageTitle}</Text>
          </Space>

          <Space size="middle" wrap>
            {isAdmin && availableUpdate?.has_update && (
              <Tag
                color="success"
                icon={<CloudDownloadOutlined />}
                style={{ cursor: 'pointer', padding: '4px 10px', fontSize: 13 }}
                onClick={() => navigate('/backups')}
              >
                Доступна v{availableUpdate.latest_version}
              </Tag>
            )}
            <Tag color={roleColorMap[user?.role || ''] || 'default'} style={{ padding: '4px 10px', fontSize: 13 }}>
              {roleNameMap[user?.role || ''] || user?.role}
            </Tag>
            <Space>
              <UserOutlined />
              <Text strong>{user?.full_name}</Text>
            </Space>
            <Button icon={<LockOutlined />} type="text" onClick={() => setPwdModalOpen(true)}>
              Сменить пароль
            </Button>
            <Button icon={<LogoutOutlined />} danger type="text" onClick={logout}>
              Выйти
            </Button>
          </Space>
        </Header>

        <Content style={{ margin: '20px 24px 0', overflow: 'initial' }}>
          <Outlet />
        </Content>

        <Layout.Footer style={{ textAlign: 'center', color: '#8c8c8c', fontSize: 12 }}>
          Информационная система транспортного отдела © 2026. Поддержка многопользовательской работы.
        </Layout.Footer>
      </Layout>

      <Modal
        title="Смена пароля"
        open={pwdModalOpen}
        onCancel={() => {
          setPwdModalOpen(false);
          pwdForm.resetFields();
        }}
        onOk={() => pwdForm.submit()}
        confirmLoading={pwdLoading}
        okText="Сохранить"
        cancelText="Отмена"
      >
        <Form form={pwdForm} layout="vertical" onFinish={handleChangePassword}>
          <Form.Item
            name="current_password"
            label="Текущий пароль"
            rules={[{ required: true, message: 'Введите текущий пароль' }]}
          >
            <Input.Password />
          </Form.Item>
          <Form.Item
            name="new_password"
            label="Новый пароль"
            rules={[
              { required: true, message: 'Введите новый пароль' },
              { min: 4, message: 'Минимум 4 символа' },
            ]}
          >
            <Input.Password />
          </Form.Item>
          <Form.Item
            name="confirm_password"
            label="Подтвердите новый пароль"
            dependencies={['new_password']}
            rules={[
              { required: true, message: 'Подтвердите новый пароль' },
              ({ getFieldValue }) => ({
                validator(_, value) {
                  if (!value || getFieldValue('new_password') === value) {
                    return Promise.resolve();
                  }
                  return Promise.reject(new Error('Пароли не совпадают'));
                },
              }),
            ]}
          >
            <Input.Password />
          </Form.Item>
        </Form>
      </Modal>
    </Layout>
  );
};
