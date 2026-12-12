#import "GameViewController.h"
#import "PythonRunner.h"
#import <WebKit/WebKit.h>

@interface GameViewController () <WKNavigationDelegate, WKUIDelegate, UIScrollViewDelegate>
@property (nonatomic, strong) WKWebView *webView;
@property (nonatomic, strong) UIView *overlay;
@property (nonatomic, strong) UILabel *label;
@property (nonatomic, strong) UIActivityIndicatorView *spinner;
@property (nonatomic, strong) UIButton *retryButton;
@property (nonatomic, copy) NSString *home;
@property (nonatomic, copy) NSString *baseURL;
@property (nonatomic, strong) NSTimer *timer;
@property (nonatomic, strong) NSDate *startedAt;
@property (nonatomic, assign) BOOL pinging;
@property (nonatomic, assign) BOOL loaded;
@end

@implementation GameViewController

#pragma mark - Paths

- (NSString *)docsPath {
    return NSSearchPathForDirectoriesInDomains(NSDocumentDirectory, NSUserDomainMask, YES).firstObject;
}

- (NSString *)prepareHome {
    NSString *support = NSSearchPathForDirectoriesInDomains(NSApplicationSupportDirectory, NSUserDomainMask, YES).firstObject;
    NSString *home = [support stringByAppendingPathComponent:@"BangBang"];
    NSFileManager *fm = [NSFileManager defaultManager];
    NSString *www = [home stringByAppendingPathComponent:@"www"];
    NSString *download = [home stringByAppendingPathComponent:@"download"];
    for (NSString *dir in @[home, www, download, [home stringByAppendingPathComponent:@"state"]]) {
        [fm createDirectoryAtPath:dir withIntermediateDirectories:YES attributes:nil error:nil];
    }
    // ~3 GB of game resources: keep them out of iCloud/iTunes backups.
    for (NSString *dir in @[www, download]) {
        [[NSURL fileURLWithPath:dir] setResourceValue:@YES forKey:NSURLIsExcludedFromBackupKey error:nil];
    }
    [fm removeItemAtPath:[home stringByAppendingPathComponent:@"state/url.txt"] error:nil];
    [fm removeItemAtPath:[home stringByAppendingPathComponent:@"state/error.txt"] error:nil];
    return home;
}

#pragma mark - View

- (void)viewDidLoad {
    [super viewDidLoad];
    self.view.backgroundColor = [UIColor blackColor];

    WKWebViewConfiguration *config = [[WKWebViewConfiguration alloc] init];
    config.allowsInlineMediaPlayback = YES;
    config.mediaTypesRequiringUserActionForPlayback = WKAudiovisualMediaTypeNone;
    config.websiteDataStore = [WKWebsiteDataStore defaultDataStore];
    NSString *build = [[NSBundle mainBundle] objectForInfoDictionaryKey:@"CFBundleVersion"] ?: @"0";
    NSString *versionJS = [NSString stringWithFormat:@"window.__bbAppBuild=%ld;", (long)build.integerValue];
    [config.userContentController addUserScript:[[WKUserScript alloc] initWithSource:versionJS
                                                                       injectionTime:WKUserScriptInjectionTimeAtDocumentStart
                                                                    forMainFrameOnly:YES]];
    NSString *touchPath = [[NSBundle mainBundle] pathForResource:@"touch" ofType:@"js"];
    NSString *touch = touchPath ? [NSString stringWithContentsOfFile:touchPath encoding:NSUTF8StringEncoding error:nil] : nil;
    if (touch.length) {
        WKUserScript *script = [[WKUserScript alloc] initWithSource:touch
                                                      injectionTime:WKUserScriptInjectionTimeAtDocumentEnd
                                                   forMainFrameOnly:YES];
        [config.userContentController addUserScript:script];
    }

    self.webView = [[WKWebView alloc] initWithFrame:CGRectZero configuration:config];
    self.webView.translatesAutoresizingMaskIntoConstraints = NO;
    self.webView.navigationDelegate = self;
    self.webView.UIDelegate = self;
    self.webView.opaque = NO;
    self.webView.backgroundColor = [UIColor blackColor];
    self.webView.scrollView.backgroundColor = [UIColor blackColor];
    self.webView.scrollView.scrollEnabled = NO;
    self.webView.scrollView.bounces = NO;
    self.webView.scrollView.delegate = self;
    self.webView.scrollView.contentInsetAdjustmentBehavior = UIScrollViewContentInsetAdjustmentNever;
    if (@available(iOS 16.4, *)) {
        self.webView.inspectable = YES;
    }
    [self.view addSubview:self.webView];
    UILayoutGuide *safe = self.view.safeAreaLayoutGuide;
    [NSLayoutConstraint activateConstraints:@[
        [self.webView.leadingAnchor constraintEqualToAnchor:safe.leadingAnchor],
        [self.webView.trailingAnchor constraintEqualToAnchor:safe.trailingAnchor],
        [self.webView.topAnchor constraintEqualToAnchor:self.view.topAnchor],
        [self.webView.bottomAnchor constraintEqualToAnchor:self.view.bottomAnchor],
    ]];

    [self buildOverlay];

    self.home = [self prepareHome];
    self.startedAt = [NSDate date];
    [PythonRunner startWithHome:self.home docs:[self docsPath]];
    self.timer = [NSTimer scheduledTimerWithTimeInterval:0.4 target:self selector:@selector(tick)
                                                userInfo:nil repeats:YES];

    [[NSNotificationCenter defaultCenter] addObserver:self selector:@selector(willEnterForeground)
                                                 name:UIApplicationWillEnterForegroundNotification object:nil];
}

- (void)buildOverlay {
    self.overlay = [[UIView alloc] init];
    self.overlay.translatesAutoresizingMaskIntoConstraints = NO;
    self.overlay.backgroundColor = [UIColor colorWithRed:0.04 green:0.10 blue:0.17 alpha:1];
    [self.view addSubview:self.overlay];

    self.spinner = [[UIActivityIndicatorView alloc] initWithActivityIndicatorStyle:UIActivityIndicatorViewStyleLarge];
    self.spinner.color = [UIColor whiteColor];
    self.spinner.translatesAutoresizingMaskIntoConstraints = NO;
    [self.spinner startAnimating];
    [self.overlay addSubview:self.spinner];

    self.label = [[UILabel alloc] init];
    self.label.translatesAutoresizingMaskIntoConstraints = NO;
    self.label.textColor = [UIColor whiteColor];
    self.label.font = [UIFont boldSystemFontOfSize:22];
    self.label.numberOfLines = 0;
    self.label.textAlignment = NSTextAlignmentCenter;
    self.label.text = @"BANG BANG\nĐang khởi động…";
    [self.overlay addSubview:self.label];

    self.retryButton = [UIButton buttonWithType:UIButtonTypeSystem];
    self.retryButton.translatesAutoresizingMaskIntoConstraints = NO;
    [self.retryButton setTitle:@"Tải lại" forState:UIControlStateNormal];
    self.retryButton.titleLabel.font = [UIFont boldSystemFontOfSize:24];
    self.retryButton.hidden = YES;
    [self.retryButton addTarget:self action:@selector(retry) forControlEvents:UIControlEventTouchUpInside];
    [self.overlay addSubview:self.retryButton];

    [NSLayoutConstraint activateConstraints:@[
        [self.overlay.leadingAnchor constraintEqualToAnchor:self.view.leadingAnchor],
        [self.overlay.trailingAnchor constraintEqualToAnchor:self.view.trailingAnchor],
        [self.overlay.topAnchor constraintEqualToAnchor:self.view.topAnchor],
        [self.overlay.bottomAnchor constraintEqualToAnchor:self.view.bottomAnchor],
        [self.spinner.centerXAnchor constraintEqualToAnchor:self.overlay.centerXAnchor],
        [self.spinner.bottomAnchor constraintEqualToAnchor:self.label.topAnchor constant:-16],
        [self.label.centerXAnchor constraintEqualToAnchor:self.overlay.centerXAnchor],
        [self.label.centerYAnchor constraintEqualToAnchor:self.overlay.centerYAnchor constant:10],
        [self.label.widthAnchor constraintLessThanOrEqualToAnchor:self.overlay.widthAnchor multiplier:0.9],
        [self.retryButton.centerXAnchor constraintEqualToAnchor:self.overlay.centerXAnchor],
        [self.retryButton.topAnchor constraintEqualToAnchor:self.label.bottomAnchor constant:16],
    ]];
}

- (void)showOverlay:(NSString *)text spinning:(BOOL)spinning retry:(BOOL)retry {
    self.overlay.hidden = NO;
    self.label.text = text;
    if (spinning) [self.spinner startAnimating]; else [self.spinner stopAnimating];
    self.retryButton.hidden = !retry;
}

#pragma mark - Startup polling

- (NSString *)readState:(NSString *)name {
    NSString *path = [[self.home stringByAppendingPathComponent:@"state"] stringByAppendingPathComponent:name];
    NSString *text = [NSString stringWithContentsOfFile:path encoding:NSUTF8StringEncoding error:nil];
    return [text stringByTrimmingCharactersInSet:[NSCharacterSet whitespaceAndNewlineCharacterSet]];
}

- (void)tick {
    if (self.loaded) return;
    NSString *error = [self readState:@"error.txt"];
    if (error.length) {
        if (error.length > 1500) error = [error substringToIndex:1500];
        [self showOverlay:[NSString stringWithFormat:@"Không khởi động được:\n%@", error] spinning:NO retry:NO];
        self.label.font = [UIFont systemFontOfSize:15];
        self.label.textAlignment = NSTextAlignmentLeft;
        [self.timer invalidate];
        return;
    }
    NSString *url = [self readState:@"url.txt"];
    if (!url.length || self.pinging) {
        if ([[NSDate date] timeIntervalSinceDate:self.startedAt] > 8) {
            self.label.text = @"BANG BANG\nĐang chuẩn bị dữ liệu…\n(lần đầu có thể mất vài chục giây)";
        }
        return;
    }
    self.pinging = YES;
    NSURL *ping = [NSURL URLWithString:[url stringByAppendingString:@"/__ios/ping"]];
    NSURLRequest *request = [NSURLRequest requestWithURL:ping cachePolicy:NSURLRequestReloadIgnoringLocalCacheData
                                         timeoutInterval:2];
    [[[NSURLSession sharedSession] dataTaskWithRequest:request completionHandler:^(NSData *data, NSURLResponse *response, NSError *err) {
        dispatch_async(dispatch_get_main_queue(), ^{
            self.pinging = NO;
            if (!err && [(NSHTTPURLResponse *)response statusCode] == 200 && !self.loaded) {
                self.loaded = YES;
                self.baseURL = url;
                [self.timer invalidate];
                [self.webView loadRequest:[NSURLRequest requestWithURL:[NSURL URLWithString:[url stringByAppendingString:@"/__ios/"]]]];
            }
        });
    }] resume];
}

- (void)retry {
    if (self.baseURL) {
        [self showOverlay:@"Đang tải lại…" spinning:YES retry:NO];
        [self.webView loadRequest:[NSURLRequest requestWithURL:[NSURL URLWithString:[self.baseURL stringByAppendingString:@"/__ios/"]]]];
    }
}

- (void)willEnterForeground {
    if (!self.baseURL) return;
    NSURL *ping = [NSURL URLWithString:[self.baseURL stringByAppendingString:@"/__ios/ping"]];
    NSURLRequest *request = [NSURLRequest requestWithURL:ping cachePolicy:NSURLRequestReloadIgnoringLocalCacheData
                                         timeoutInterval:3];
    [[[NSURLSession sharedSession] dataTaskWithRequest:request completionHandler:^(NSData *data, NSURLResponse *response, NSError *err) {
        if (!err && [(NSHTTPURLResponse *)response statusCode] == 200) return;
        dispatch_async(dispatch_get_main_queue(), ^{
            [self showOverlay:@"Server game đã bị iOS dừng khi app chạy nền.\nHãy vuốt tắt hẳn app BangBang rồi mở lại."
                     spinning:NO retry:YES];
        });
    }] resume];
}

#pragma mark - WKWebView

- (void)webView:(WKWebView *)webView decidePolicyForNavigationAction:(WKNavigationAction *)navigationAction
    decisionHandler:(void (^)(WKNavigationActionPolicy))decisionHandler {
    NSURL *url = navigationAction.request.URL;
    NSString *scheme = url.scheme.lowercaseString ?: @"";
    BOOL local = [url.host isEqualToString:@"127.0.0.1"] || [url.host isEqualToString:@"localhost"];
    BOOL internal = [@[@"about", @"blob", @"data", @"javascript"] containsObject:scheme];
    BOOL mainFrame = navigationAction.targetFrame == nil || navigationAction.targetFrame.isMainFrame;
    if (mainFrame && !internal && !local && url) {
        // Update links (GitHub, TrollStore apple-magnifier://, ...) open outside the game.
        [[UIApplication sharedApplication] openURL:url options:@{} completionHandler:nil];
        decisionHandler(WKNavigationActionPolicyCancel);
        return;
    }
    decisionHandler(WKNavigationActionPolicyAllow);
}

- (void)webView:(WKWebView *)webView didFinishNavigation:(WKNavigation *)navigation {
    self.overlay.hidden = YES;
    webView.scrollView.pinchGestureRecognizer.enabled = NO;
}

- (void)webView:(WKWebView *)webView didFailProvisionalNavigation:(WKNavigation *)navigation withError:(NSError *)error {
    [self showOverlay:[NSString stringWithFormat:@"Không mở được trang game:\n%@", error.localizedDescription]
             spinning:NO retry:YES];
}

- (void)webViewWebContentProcessDidTerminate:(WKWebView *)webView {
    // WebKit was killed (usually low memory): reload the game page.
    [self retry];
}

- (WKWebView *)webView:(WKWebView *)webView createWebViewWithConfiguration:(WKWebViewConfiguration *)configuration
   forNavigationAction:(WKNavigationAction *)navigationAction windowFeatures:(WKWindowFeatures *)windowFeatures {
    // Links that open a new window (target=_blank / window.open) load in place.
    if (navigationAction.request.URL) [webView loadRequest:navigationAction.request];
    return nil;
}

- (void)webView:(WKWebView *)webView runJavaScriptAlertPanelWithMessage:(NSString *)message
 initiatedByFrame:(WKFrameInfo *)frame completionHandler:(void (^)(void))completionHandler {
    UIAlertController *alert = [UIAlertController alertControllerWithTitle:nil message:message
                                                            preferredStyle:UIAlertControllerStyleAlert];
    [alert addAction:[UIAlertAction actionWithTitle:@"OK" style:UIAlertActionStyleDefault
                                            handler:^(UIAlertAction *a) { completionHandler(); }]];
    [self presentViewController:alert animated:YES completion:nil];
}

- (void)webView:(WKWebView *)webView runJavaScriptConfirmPanelWithMessage:(NSString *)message
 initiatedByFrame:(WKFrameInfo *)frame completionHandler:(void (^)(BOOL))completionHandler {
    UIAlertController *alert = [UIAlertController alertControllerWithTitle:nil message:message
                                                            preferredStyle:UIAlertControllerStyleAlert];
    [alert addAction:[UIAlertAction actionWithTitle:@"Huỷ" style:UIAlertActionStyleCancel
                                            handler:^(UIAlertAction *a) { completionHandler(NO); }]];
    [alert addAction:[UIAlertAction actionWithTitle:@"OK" style:UIAlertActionStyleDefault
                                            handler:^(UIAlertAction *a) { completionHandler(YES); }]];
    [self presentViewController:alert animated:YES completion:nil];
}

- (void)webView:(WKWebView *)webView runJavaScriptTextInputPanelWithPrompt:(NSString *)prompt
    defaultText:(NSString *)defaultText initiatedByFrame:(WKFrameInfo *)frame
completionHandler:(void (^)(NSString *))completionHandler {
    UIAlertController *alert = [UIAlertController alertControllerWithTitle:nil message:prompt
                                                            preferredStyle:UIAlertControllerStyleAlert];
    [alert addTextFieldWithConfigurationHandler:^(UITextField *field) { field.text = defaultText; }];
    [alert addAction:[UIAlertAction actionWithTitle:@"Huỷ" style:UIAlertActionStyleCancel
                                            handler:^(UIAlertAction *a) { completionHandler(nil); }]];
    [alert addAction:[UIAlertAction actionWithTitle:@"OK" style:UIAlertActionStyleDefault
                                            handler:^(UIAlertAction *a) { completionHandler(alert.textFields.firstObject.text); }]];
    [self presentViewController:alert animated:YES completion:nil];
}

- (UIView *)viewForZoomingInScrollView:(UIScrollView *)scrollView {
    return nil; // no pinch zoom
}

#pragma mark - Full screen landscape

- (BOOL)prefersStatusBarHidden { return YES; }
- (BOOL)prefersHomeIndicatorAutoHidden { return YES; }
- (UIRectEdge)preferredScreenEdgesDeferringSystemGestures { return UIRectEdgeAll; }
- (UIInterfaceOrientationMask)supportedInterfaceOrientations { return UIInterfaceOrientationMaskLandscape; }
- (UIInterfaceOrientation)preferredInterfaceOrientationForPresentation { return UIInterfaceOrientationLandscapeRight; }

@end
