#pragma once

#include <QByteArray>
#include <QObject>
#include <QPointer>
#include <QString>

class QHttpServer;
class QTcpServer;

class OAuthCallbackServer : public QObject {
	Q_OBJECT
public:
	explicit OAuthCallbackServer(QObject *parent = nullptr);
	~OAuthCallbackServer() override;

	bool start(QString *errorStr = nullptr);
	void stop();
	bool isRunning() const;

signals:
	void tokenReceived(const QString &accessToken);
	void error(const QString &error);

private:
	void setupRoutes();
	void scheduleStop() const;
	static QByteArray callBackHtml();

	QPointer<QHttpServer> m_server;
	QPointer<QTcpServer> m_tcpServer;
};


