#pragma once

#include <QObject>
#include <QString>

class AniListAuthService;
class Keyring;

class AuthController : public QObject {
	Q_OBJECT
public:
	enum class State {
		Unknown,
		LoggedOut,
		LoggingIn,
		LoggedIn
	};
	Q_ENUM(State)

	explicit AuthController(AniListAuthService *authService, Keyring *keyring, QObject *parent = nullptr);
	~AuthController() override = default;

	void restoreSession() const;
	void login();
	void logout();
	State state() const;

signals:
	void stateChanged(State state);
	void errorOccurred(const QString &error);

private:
	void setState(State state);
	void setupConnection();

	AniListAuthService *m_authService;
	Keyring *m_keyring;
	State m_state = State::Unknown;
	QString m_pendingToken;
};


