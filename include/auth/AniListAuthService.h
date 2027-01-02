#pragma once

#include <QObject>
#include <QString>

#include "Constants.h"

class OAuthCallbackServer;
class QTimer;

class AniListAuthService : public QObject {
	Q_OBJECT
public:
	explicit AniListAuthService(OAuthCallbackServer *callbackServer, QString clientId = CLIENT_ID, QObject *parent = nullptr);
	~AniListAuthService() override = default;

	void startLogin();
	void cancelLogin() const;

signals:
	void tokenReceived(const QString &accessToken);
	void authFailed(const QString &error);

private:
	void cleanEverything() const;
	void setupConnections();

	QString m_clientId;
	QTimer *m_timeoutTimer;
	OAuthCallbackServer *m_callbackServer;
};
