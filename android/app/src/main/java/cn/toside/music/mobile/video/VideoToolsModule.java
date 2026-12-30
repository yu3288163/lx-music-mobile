package cn.toside.music.mobile.video;

import android.app.PictureInPictureParams;
import android.content.res.Configuration;
import android.os.Build;
import android.util.Rational;

import androidx.annotation.NonNull;

import com.facebook.react.bridge.ReactApplicationContext;
import com.facebook.react.bridge.ReactContextBaseJavaModule;
import com.facebook.react.bridge.ReactMethod;

/**
 * [二开] 视频播放辅助：画中画（PiP）+ 横竖屏切换
 * 供 VideoPlayerModal 调用。
 */
public class VideoToolsModule extends ReactContextBaseJavaModule {

  public static final String REACT_NAME = "VideoTools";

  public VideoToolsModule(ReactApplicationContext reactContext) {
    super(reactContext);
  }

  @NonNull
  @Override
  public String getName() {
    return REACT_NAME;
  }

  /**
   * 进入画中画模式。需 API 26+；MainActivity 需 android:supportsPictureInPicture="true"。
   * 画面比例固定 16:9（车 U 盘 MV 基本都是横屏视频）。
   */
  @ReactMethod
  public void enterPip() {
    try {
      final android.app.Activity activity = getCurrentActivity();
      if (activity == null) return;
      if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return;
      // 已处于 PiP 则忽略
      if (isInPip(activity)) return;
      PictureInPictureParams.Builder builder = new PictureInPictureParams.Builder()
          .setAspectRatio(new Rational(16, 9));
      activity.enterPictureInPictureMode(builder.build());
    } catch (Exception ignore) {
      // 部分机型/场景会抛 IllegalStateException，静默失败即可
    }
  }

  /**
   * 切换横竖屏：landscape=true 横屏（传感器方向），false 竖屏
   */
  @ReactMethod
  public void setOrientation(final boolean landscape) {
    final android.app.Activity activity = getCurrentActivity();
    if (activity == null) return;
    activity.runOnUiThread(() -> {
      if (landscape) {
        activity.setRequestedOrientation(android.content.pm.ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE);
      } else {
        activity.setRequestedOrientation(android.content.pm.ActivityInfo.SCREEN_ORIENTATION_PORTRAIT);
      }
    });
  }

  private static boolean isInPip(android.app.Activity activity) {
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
      return activity.isInPictureInPictureMode();
    }
    return false;
  }
}
